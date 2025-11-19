"""
This module provides an API orchestration framework for chaining multiple API calls in sequence.
It handles the flow of data between APIs and provides comprehensive error handling and logging.
"""

from dataclasses import dataclass
import json
import sys
from typing import Any, Callable, Dict, List, Optional, Union

from fastapi import Request

from src.common.exceptions import AppBaseError
from src.common.responses import CustomJSONResponse
from src.common.traceback_utils import traceback_to_dict
from src.core.log import logger


class OrchestrationError(AppBaseError):
    """Exception raised for errors during API orchestration."""

    pass


@dataclass
class StepError:
    """Represents an error that occurred during step execution."""

    step_name: str
    status_code: int
    error_details: Dict[str, Any]
    step_number: int
    previous_steps_data: Dict[str, Any]


@dataclass
class StepResult:
    """Represents the result of a step execution."""

    success: bool
    response: CustomJSONResponse
    error: Optional[StepError] = None


@dataclass
class APIStep:
    """Represents a single step in the API orchestration process.

    Args:
        handler: The API handler function to be called
        input_mapping: Dictionary mapping previous outputs to this step's inputs
                     Values can be either string paths or callable functions
        output_mapping: Optional dictionary mapping this step's output to standardized keys
        required_fields: Optional list of required fields for this step
        name: Optional step name for logging and debugging
    """

    handler: Callable
    input_mapping: Dict[str, Union[str, Callable]]
    output_mapping: Optional[Dict[str, str]] = None
    required_fields: Optional[List[str]] = None
    name: Optional[str] = None

    @property
    def step_name(self) -> str:
        """Get the name of the step, falling back to handler name if not set.

        Returns:
            str: The name of the step or the handler name if not set.
        """
        return self.name or self.handler.__name__


class DataExtractor:
    """Handles data extraction and mapping logic."""

    @staticmethod
    def get_nested_value(data: Dict[str, Any], path: str) -> Any:
        """Get value from nested dictionary using dot notation path.

        Args:
            data: The dictionary to extract value from.
            path: Dot notation path to the desired value.

        Returns:
            Any: The value at the specified path, or None if not found.
        """
        current = data
        for part in path.split('.'):
            if not isinstance(current, dict):
                return None
            current = current.get(part, {})
        return current

    @classmethod
    def map_data(
        cls, mapping: Dict[str, Union[str, Callable]], source_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Map data from source using provided mapping.

        Args:
            mapping: Dictionary mapping target keys to source paths or callables.
            source_data: Source data dictionary to extract values from.
            cls: The class instance.

        Returns:
            Dict[str, Any]: Mapped data dictionary.
        """
        mapped_data = {}
        for target_key, source_path in mapping.items():
            if callable(source_path):
                mapped_data[target_key] = source_path(source_data)
            elif isinstance(source_path, str) and (
                value := cls.get_nested_value(source_data, source_path)
            ):
                mapped_data[target_key] = value
        return mapped_data


class ErrorResponseBuilder:
    """Handles creation of error responses."""

    @staticmethod
    def log_error(message: str, error: Optional[Exception] = None, **extra_fields) -> None:
        """Log error with consistent format.

        Args:
            message: The error message to log.
            error: Optional exception object.
            extra_fields: Additional fields to include in the log.
        """
        log_data = {
            "error": str(error) if error else None,
            "traceback": traceback_to_dict(sys.exc_info()) if error else None,
            **extra_fields,
        }
        log_data = {k: v for k, v in log_data.items() if v is not None}

        logger.log_agnostic(level="ERROR", message=message, extra_fields=log_data)

    @staticmethod
    def create_error_response(
        message: str, status_code: int, **error_details
    ) -> CustomJSONResponse:
        """Create a consistent error response.

        Args:
            message: Error message to include in the response.
            status_code: HTTP status code for the response.
            error_details: Additional error details to include in the response.

        Returns:
            CustomJSONResponse: JSON response containing the error details.
        """
        return CustomJSONResponse(
            content={"error": {"message": message, **error_details}}, status_code=status_code
        )


class APIOrchestrator:
    """Orchestrates multiple API calls in sequence."""

    def __init__(self, steps: List[APIStep]):
        """Initialize the API orchestrator.

        Args:
            steps: List of API steps to execute in sequence.
        """
        self.steps = steps
        self.context = {}
        self.data_extractor = DataExtractor()
        self.error_builder = ErrorResponseBuilder()

    async def execute(self, initial_request: Request) -> CustomJSONResponse:
        """Execute the API chain with the given initial request.

        Args:
            initial_request: The initial HTTP request to process.
        """
        try:
            await self._initialize_context(initial_request)

            for step_number, step in enumerate(self.steps, 1):
                step_result = await self._execute_step(step, step_number)
                if not step_result.success:
                    return step_result.response
                self._process_step_output(step, step_result.response)

            return self._prepare_final_response()

        except Exception as e:  # noqa BLE001
            return self._handle_orchestration_error(e)

    async def _initialize_context(self, request: Request) -> None:
        """Initialize the context with the initial request data.

        Args:
            request: The initial HTTP request to extract data from.
        """
        self.context['initial_data'] = await request.json()

    async def _execute_step(self, step: APIStep, step_number: int) -> StepResult:
        """Execute a single step in the orchestration.

        Args:
            step: The API step to execute.
            step_number: The current step number in the sequence.
        """
        try:
            # Validate and prepare input
            step_input = self.data_extractor.map_data(step.input_mapping, self.context)
            if missing_fields := self._validate_required_fields(step, step_input):
                return self._create_missing_fields_error(step, step_number, missing_fields)

            # Execute handler
            logger.log_agnostic(
                level="INFO",
                message=f"Executing step {step_number}/{len(self.steps)}: {step.step_name}",
                extra_fields={"step_input": step_input},
            )

            result = await self._call_handler(step, step_input)

            # Validate response
            if not isinstance(result, CustomJSONResponse):
                return self._create_invalid_response_error(step, step_number, result)

            if result.status_code != 200:
                return self._create_step_error_result(step, result, step_number)

            return StepResult(success=True, response=result)

        except Exception as e:  # noqa BLE001
            return self._handle_step_error(step, step_number, e)

    def _validate_required_fields(self, step: APIStep, input_data: Dict[str, Any]) -> List[str]:
        """Validate required fields are present in input data.

        Args:
            step: The API step being validated.
            input_data: The input data to validate.

        Returns:
            List[str]: List of missing required field names.
        """
        if not step.required_fields:
            return []
        return [field for field in step.required_fields if field not in input_data]

    async def _call_handler(self, step: APIStep, step_input: Dict[str, Any]) -> CustomJSONResponse:
        """Call the handler with prepared input.

        Args:
            step: The API step containing the handler to call.
            step_input: The prepared input data for the handler.

        Returns:
            CustomJSONResponse: The response from the handler.
        """
        # Create an async request scope
        scope = {
            "type": "http",
            "method": "POST",
            "path": "/",
            "headers": [(b"content-type", b"application/json")],
        }

        # Create async receive function
        async def receive():
            """Async function to receive HTTP request data.

            Returns:
                Dict[str, Any]: Dictionary containing the HTTP request data with encoded JSON body.
            """
            return {
                "type": "http.request",
                "body": json.dumps(step_input).encode(),
                "more_body": False,
            }

        # Create async send function
        async def send(message):
            """Async function to handle sending messages during request processing.

            Args:
                message: The message to be processed during the request lifecycle.
            """
            pass

        return await step.handler(Request(scope=scope, receive=receive, send=send))

    def _process_step_output(self, step: APIStep, result: CustomJSONResponse) -> None:
        """Process and store step output in context.

        Args:
            step: The API step that produced the output.
            result: The response from the step execution.
        """
        output_data = json.loads(result.body.decode('utf-8'))
        if step.output_mapping:
            mapped_output = self.data_extractor.map_data(step.output_mapping, output_data)
            self.context[step.step_name] = mapped_output
        else:
            self.context[step.step_name] = output_data

    def _create_step_error_result(
        self, step: APIStep, response: CustomJSONResponse, step_number: int
    ) -> StepResult:
        """Create an error result from a failed response.

        Args:
            step: The API step that failed.
            response: The error response from the step.
            step_number: The current step number in the sequence.

        Returns:
            StepResult: Result containing the error details.
        """
        error = StepError(
            step_name=step.step_name,
            status_code=response.status_code,
            error_details=json.loads(response.body.decode('utf-8')),
            step_number=step_number,
            previous_steps_data=self.context,
        )

        self.error_builder.log_error(
            message=f"Step {step.step_name} failed with status {response.status_code}",
            extra_fields={
                "step_number": step_number,
                "total_steps": len(self.steps),
                "error_details": error.error_details,
                "previous_steps": error.previous_steps_data,
            },
        )

        error_response = self.error_builder.create_error_response(
            message=f"Failed at step {step_number}: {step.step_name}",
            status_code=response.status_code,
            step_details={
                "name": error.step_name,
                "number": error.step_number,
                "total_steps": len(self.steps),
            },
            error_details=error.error_details,
            previous_steps_data=error.previous_steps_data,
        )

        return StepResult(success=False, response=error_response, error=error)

    def _create_missing_fields_error(
        self, step: APIStep, step_number: int, missing_fields: List[str]
    ) -> StepResult:
        """Create an error result for missing required fields.

        Args:
            step: The API step with missing fields.
            step_number: The current step number in the sequence.
            missing_fields: List of field names that are missing.

        Returns:
            StepResult: Result containing the error details.
        """
        response = self.error_builder.create_error_response(
            message=f"Missing required fields for step {step_number}: {step.step_name}",
            status_code=400,
            missing_fields=missing_fields,
        )
        return StepResult(success=False, response=response)

    def _create_invalid_response_error(
        self, step: APIStep, step_number: int, result: Any
    ) -> StepResult:
        """Create an error result for invalid response type.

        Args:
            step: The API step that produced invalid response.
            step_number: The current step number in the sequence.
            result: The invalid response received.

        Returns:
            StepResult: Result containing the error details.
        """
        response = self.error_builder.create_error_response(
            message=f"Step {step_number} returned invalid response type",
            status_code=500,
            step=step.step_name,
            expected="CustomJSONResponse",
            received=type(result).__name__,
        )
        return StepResult(success=False, response=response)

    def _handle_step_error(self, step: APIStep, step_number: int, error: Exception) -> StepResult:
        """Handle an exception that occurred during step execution.

        Args:
            step: The API step where the error occurred.
            step_number: The current step number in the sequence.
            error: The exception that was raised.

        Returns:
            StepResult: Result containing the error details.
        """
        self.error_builder.log_error(
            message=f"Error executing step {step_number}: {str(error)}",
            error=error,
            extra_fields={
                "step": step.step_name,
                "step_number": step_number,
                "previous_steps_data": self.context,
            },
        )

        response = self.error_builder.create_error_response(
            message=f"Error executing step {step_number}: {step.step_name}",
            status_code=500,
            details=str(error),
            step_number=step_number,
            previous_steps_data=self.context,
        )
        return StepResult(success=False, response=response)

    def _handle_orchestration_error(self, error: Exception) -> CustomJSONResponse:
        """Handle an exception that occurred during orchestration.

        Args:
            error: The exception that was raised.
        """
        self.error_builder.log_error(
            message="Orchestration failed", error=error, extra_fields={"context": self.context}
        )

        raise OrchestrationError(
            message="API orchestration failed",
            details={"error": str(error), "context": self.context},
        ) from error

    def _prepare_final_response(self) -> CustomJSONResponse:
        """Prepare the final success response.

        Returns:
            CustomJSONResponse: Response containing the final context data.
        """
        return CustomJSONResponse(content={"result": self.context}, status_code=200)

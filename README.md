# Repository Guidelines

## Project Structure & Modules
- Source lives under `src/`.
  - `src/app/` application features (transformation, matching, QA, web extraction).
  - `src/core/` env loading, logging, orchestration.
  - `src/common/` shared errors, responses, validation, context.
  - `src/handlers/` HTTP handlers and health checks.
  - `src/db/` persistence (e.g., `postgresql/`).
  - `src/cloud_services/` AWS helpers.
  - `src/settings/` configs (`config.yml`, app settings/secrets).
  - `src/tests/` pytest suites and fixtures.
- Dev scripts in `src/devops/scripts/` (format, lint, reset env).
- Entrypoints: `start_app.py` (preferred) and `main.py` (FastAPI `app`).

## Build, Test, Run
- Install (Python 3.12+): `pip install -e .`
- Run API (auto-reload in dev):
  - PowerShell: `$env:DEPLOYMENT_CONFIG__SERVER='dev'; python .\\start_app.py`
  - Bash: `export DEPLOYMENT_CONFIG__SERVER=dev && python start_app.py`
- Tests: `pytest -q` (uses `src/tests/`, asyncio auto mode).
- Lint/format (Unix): `bash src/devops/scripts/format_and_lint.sh`
  - Or individually: `ruff check .` and `black .`

## Component Guides
The SmartCrop solution in `src/app/` is split into four cooperating components. Each section below lists the public endpoints, highlights the key business flow, and calls out the database tables, FTP/S3 touchpoints, and supporting services you will interact with most often.

### SmartCrop API (`src/app/smartcrop`)
This FastAPI surface mirrors the legacy .NET SmartCrop controllers. Query parameter names are intentionally case-sensitive and JSON payloads retain PascalCase fields defined in `src/app/smartcrop/common/models.py`.

#### Endpoints
**Image Workflow (`/image`)**

| Method | Path | Purpose | Workflow Highlights |
| ------ | ---- | ------- | ------------------- |
| GET | `/image/GetImageInfo?providerName={name}&user={id}` | Locks the next batch of rows for a provider. | Selects rows from `smartcrop_programimage` in `Status=1/CurrentState=0`, stamps `CurrentState=1`, records locker, and streams the image (rewriting S3 URLs to CDN). |
| POST | `/image/SaveCropedImages` | Persists cropped renditions from Operators. | Updates `smartcrop_programimage` status/state, pushes base64 payloads to S3, and upserts `smartcrop_aspectratioimages` rows with crop dimensions. |
| GET | `/image/GetCroppedImageInfo?programId=&user=` | Loads programme records for QA review. | Re-locks programme rows, hydrates aspect ratio images, overlays lookups (type/language/reject reason), and downloads crops back as base64 when available. |
| GET | `/image/DeleteCroppedImageInfo?programId=&id=&imageid=` | Removes a single cropped rendition. | Deletes `smartcrop_aspectratioimages` by `(programid, aspectratioid, imageid)` after confirming the lock. |
| GET | `/image/UpdateStatus?programId=&status=&currentState=` | Finishes or resets a programme. | Bulk updates `smartcrop_programimage` rows scoped to `link_object_id` when they are still `CurrentState=1`. |
| GET | `/image/UpdateUserLockStatus?userId=` | Releases abandoned locks. | Finds rows owned by the user in `CurrentState=1`, restores `CurrentState` to the previous state or fresh queue. |
| POST | `/image/UpdateCroppedImageInfo` | Bulk updates crop metadata. | Synchronises parent `smartcrop_programimage` status/state and upserts aspect-ratio rows, re-uploading images to S3 when a payload is present. |

**Dashboard (`/dashboard`)**

| Method | Path | Purpose | Workflow Highlights |
| ------ | ---- | ------- | ------------------- |
| GET | `/dashboard/Totals` | Dashboard counters. | Reads from `view_smartcrop_total` and maps to the `Total` Pydantic model. |
| GET | `/dashboard/ProviderList` | Paginated provider metrics. | Pulls records from `view_smartcrop_providerlist_total`, slices in memory, and formats as `Providers`. |

**Lookup (`/lookup`)**

| Method | Path | Purpose | Workflow Highlights |
| ------ | ---- | ------- | ------------------- |
| GET | `/lookup/GetImageTypeLookup` | Image type picklist. | `SELECT id,title FROM smartcrop_imagetype_lookup ORDER BY id`. |
| GET | `/lookup/GetImageLanguageLookup` | Language picklist. | `SELECT id,title FROM smartcrop_imagelanguage_lookup ORDER BY id`. |
| GET | `/lookup/GetRejectReasonLookup` | Reject reason picklist. | `SELECT id,reason FROM smartcrop_rejectreason_lookup ORDER BY id`. |

**Reports (`/report`)**

| Method | Path | Purpose | Workflow Highlights |
| ------ | ---- | ------- | ------------------- |
| GET | `/report/CroppedImageReport` | Paginated activity report. | Calls `public.fncroppedimagereports(...)`, wraps rows in `CroppedImageReport`, and returns paging metadata. |
| GET | `/report/CroppedImageReportDownLoad` | XLSX export. | Calls the same function with a high page size, renders an `openpyxl` workbook, and streams it. |

**Roles (`/role`)**

| Method | Path | Purpose | Workflow Highlights |
| ------ | ---- | ------- | ------------------- |
| POST | `/role/Create` | Add a role. | Inserts into `smartcrop_role` with default audit fields. |
| POST | `/role/Delete` | Remove a role. | Deletes by name from `smartcrop_role`. |
| POST | `/role/Update` | Rename role. | Updates `smartcrop_role.role`. |
| GET | `/role/Get` | List non-active roles. | Filters `smartcrop_role` where `status <> 'active'`. |
| GET | `/role/QCdisable` | Toggle QA availability. | Blocks activation when QA work is in progress; otherwise flips `smartcrop_role.status` for `qa`. |
| GET | `/role/QCdisablestatus` | QA status. | Reads the `qa` record from `smartcrop_role`. |

**Rules (`/rule`)**

| Method | Path | Purpose | Workflow Highlights |
| ------ | ---- | ------- | ------------------- |
| POST | `/rule/Create` | Activate a rule. | Inserts `smartcrop_rule` with `isactive=1`. |
| POST | `/rule/Delete` | Soft delete. | Sets `isactive=0` in `smartcrop_rule`. |
| POST | `/rule/Update` | Edit rule. | Updates `status`, `percentage`, `isactive` fields. |
| GET | `/rule/Get` | List active rules. | Selects `smartcrop_rule WHERE isactive=1`. |

**Users (`/user`)**

| Method | Path | Purpose | Workflow Highlights |
| ------ | ---- | ------- | ------------------- |
| POST | `/user/Register` | Create user. | Validates uniqueness, hashes password, resolves role ID, inserts `smartcrop_user`. |
| POST | `/user/Update` | Update profile. | Allows password rotation, role change, and `isactive` toggle. |
| POST | `/user/UpdatePassword` | Reset password. | Updates `smartcrop_user` password and salt by email. |
| POST | `/user/Login` | Authenticate. | Looks up `smartcrop_user` joined to `smartcrop_role`, issues base64 token. |
| POST | `/user/UserRoleDetails?EmailID=` | Fetch role options. | Joins user and role tables excluding `status='active'`. |
| GET | `/user/UserList` | List users. | Returns all `smartcrop_user` rows with role titles. |
| POST | `/user/Delete` | Soft delete. | Marks `smartcrop_user.isactive=0`. |

All JSON responses (other than the report download stream) are wrapped in the shared `ResponseModel`.

#### Business Flow & Integrations
- Services live in `src/app/smartcrop/core/services.py`. Handlers only orchestrate dependency injection and response wrapping.
- Image workflows keep `smartcrop_programimage` and `smartcrop_aspectratioimages` in sync, driving Operator -> QA -> Completed state transitions while logging every lock/unlock.
- Status flags map to the enums in `src/app/smartcrop/common/constants.py`: `Status.OPERATOR (1)`, `Status.QA (2)`, `Status.COMPLETED (3)`, and `CurrentState` values (`0=new`, `1=in_progress`, `99=rejected`) are persisted alongside each programme row so the .NET-style workflow is preserved.
- Cropped images are uploaded via `AWSBotoWrapper` to the bucket resolved from `aws_config.service_accounts[].uat.smartcrop_bucket`; URLs are rewritten against `smartcrop_service.cdn.rewrite_base_url` before responses are returned.
- Lookup data is cached through simple `SELECT` statements against reference tables; reports and dashboard numbers rely on database views/functions.
- User management encrypts passwords by combining a base64 salt with the plain text (see `_encrypt_password`) and stores role references through `_role_id_from_name`, keeping compatibility with the legacy schema.

#### Tables, Views & Functions
- **Core tables:** `smartcrop_programimage`, `smartcrop_aspectratioimages`, `smartcrop_role`, `smartcrop_rule`, `smartcrop_user`.
- **Lookup tables:** `smartcrop_imagetype_lookup`, `smartcrop_imagelanguage_lookup`, `smartcrop_rejectreason_lookup`.
- **Reporting views/functions:** `view_smartcrop_total`, `view_smartcrop_providerlist_total`, `public.fncroppedimagereports` (used for both on-screen paging and XLSX exports).

### SmartCrop Filewatcher (`src/app/smartcrop_filewatcher`)
Filewatcher automates pulling provider Excel manifests (S3 or SFTP), parsing the rows, and pushing them into the SmartCrop intake tables.

#### Endpoints

| Method | Path | Purpose | Request / Params | Typical Responses |
| ------ | ---- | ------- | ---------------- | ----------------- |
| POST | `/filewatcher/run-local?folder_path={path}` | Process local Excel drop folder. | Query string `folder_path` pointing to a readable local directory containing Excel files. | `{"status": "success"}` when rows persist; `{"status": "failed"}` if parsing or persistence raises an exception. |
| POST | `/filewatcher/download-s3` | Pull new Excel files from S3 sources. | None. Sources are resolved from `app_settings.filewatcher.s3_sources`. | `{"status": "success"}` when at least one file downloads; `{"status": "no_files"}` when dedupe rejects every candidate. |
| POST | `/filewatcher/download-sftp` | Pull new Excel files from SFTP sources. | None. Connection details come from `smartcrop_ftp_config`. | `{"status": "success"}` if any files transfer; `{"status": "no_files"}` when nothing new is found. |
| POST | `/filewatcher/batch/run` | Generate SmartCrop manifest from parsed data. | None. Reads configuration from `smartcrop_filewatcher_batchjob`. | `{"status": "success", "rows": N, "file_name": "manifest.csv"}` when upload succeeds; `{"status": "no_records"}` if no rows qualified; `{"status": "csv_generation_failed"}` or `{"status": "upload_failed", "file_path": "..."}` on failure. |

#### Workflow Overview
- `FileService` chooses the processing directory from `processing_middleware.middleware[PROCESSING_MIDDLEWARE]` and classifies files with provider-specific readers (`PressSiteProvider`, `SlingProvider`, `EmailProvider`, etc.).
- Parsed rows become `InputFileModel` objects and are bulk inserted into `smartcrop_inputfiles`; new programmes are derived into `smartcrop_programimage` with default states.
- Batch sub-module (`core/batch_*`) reads aggregated rows, writes CSV manifests, and uploads them via configured transports.
- Downloaders keep an audit trail in `smartcrop_upload_files`, normalise timestamps to UTC, and honour optional proxy settings (SFTP) so that mirrored infrastructure matches the legacy topology.

#### Key Modules
- `handlers/ingestion_handlers.py`: FastAPI router exposing the four endpoints above.
- `core/file_service.py`: Orchestrates provider detection, reader selection, and persistence into the SmartCrop tables.
- `core/downloaders.py`: Implements `S3Downloader` and `SFTPDownloader`, handling deduplication and optional proxy settings.
- `core/data_service.py`: Persists parsed records to `smartcrop_inputfiles` and derives `smartcrop_programimage` rows.
- `core/providers.py`: Provider-specific Excel readers that map raw spreadsheets into `InputFileModel` instances.
- `core/batch_process.py`: Generates the provider manifest CSV and uploads it using `BatchS3Service` or `BatchFTPService`.

#### Tables & Views
- **Landing:** `smartcrop_upload_files` (download dedupe), `smartcrop_inputfiles`.
- **Derived:** `smartcrop_programimage`, `smartcrop_aspectratioimages`.
- **Batch:** View/table names are supplied through `smartcrop_filewatcher_batchjob` settings (`view_name`, `programimage_table`, `aspectratio_table`, `imagetype_table`, `role_table`).

#### FTP & Storage Notes
- S3 download sources are defined under `app_settings.filewatcher.s3_sources`; uploads use helpers in `src/cloud_services/aws/storage_utils.py`.
- SFTP connections reuse the global `smartcrop_ftp_config`, including optional proxy host/port settings.
- Credentials are stored base64-encoded (`credentials.username_b64`, `credentials.password_b64`) and decoded on demand.

#### Configuration Keys
- `smartcrop_filewatcher_settings.provider_file_type.group_[abc]` controls filename prefixes mapped to providers.
- `processing_middleware.local_filesystem.root_path` is the fallback when no middleware override is set.
- `smartcrop_service.cdn.origin_base_url` and `rewrite_base_url` are reused when rewriting asset URLs inside batch CSV rows.
- `smartcrop_filewatcher_batchjob.rows_restriction` (default from config) caps nightly manifest exports and mirrors the .NET behaviour of excluding duplicate image IDs when the cap is exceeded.

#### Logging & Monitoring
- Every download, parse, and persistence step logs through `src/core/log.py::logger.log_agnostic`, making it easy to trace runs in CloudWatch or local `logs/`.
- Deduplication and parsing decisions emit `DEBUG` logs to help diagnose skipped files or malformed rows.
- Batch runs log the provider, row counts, and upload destinations so you can reconcile nightly manifests without querying the database.

#### Running Locally
1. Set `DEPLOYMENT_CONFIG__SERVER=dev` and start the API (`python start_app.py`).
2. Ensure SmartCrop tables exist and DB credentials are valid.
3. Drop test Excel files into the configured folder and call `/filewatcher/run-local`.
4. Inspect `smartcrop_upload_files`, `smartcrop_inputfiles`, and `smartcrop_programimage` to confirm ingestion.

#### Troubleshooting Tips
- `{"status": "no_files"}` from download endpoints means dedupe rejected all candidates; check `smartcrop_upload_files`.
- Provider mismatch logs indicate the filename prefix did not align with any configured group.
- Parsing errors usually stem from header mismatches; enable DEBUG logging to inspect per-row failures.

### SmartCrop Batch Job (`src/app/smartcrop_batchjob`)
This module builds the nightly manifest that the legacy downstream systems consume.

#### Endpoint

| Method | Path | Purpose | Request / Params | Typical Responses |
| ------ | ---- | ------- | ---------------- | ----------------- |
| POST | `/batchjob/run` | Execute nightly SmartCrop batch export. | None. Uses configuration from `smartcrop_filewatcher_batchjob`. | `{"status": "completed", "rows_exported": N, "destinations": ["s3-key" \| "sftp"], "filename": "Name.csv"}` on success; `{"status": "no_data"}` when no rows qualify. |

#### Workflow Overview
- `BatchJobRunner` reads configuration from `smartcrop_filewatcher_batchjob` (output directory, view/table names, row restriction, transfer targets).
- `BatchJobDataService.collect_rows` enriches export rows, rewriting image URLs to the CDN and resolving missing image type metadata.
- `BatchJobDataAccess._apply_row_restriction` mirrors the legacy rule of emitting only `rows_restriction` rows while avoiding duplicate `imageid` entries leaked by the view.
- `BatchJobDataAccess.update_output_filenames` stamps `smartcrop_programimage` with the exported filename and handles QA/operator status transitions when QA is disabled (respecting `qc` role state).
- Transfers are handled by `S3TransferService` (AWS Boto client) and `SftpTransferService` (Paramiko), both logging each upload.

#### Tables & Views
- Primary view: `smartcrop_filewatcher_batchjob.view_name` (typically a view over programme images).
- Tables touched: `smartcrop_programimage`, `smartcrop_aspectratioimages`, `smartcrop_imagetype_lookup`, `smartcrop_role`.

#### FTP & Storage Notes
- S3 bucket/prefix reuse the `aws_config.service_accounts[].uat.smartcrop_bucket` path.
- SFTP output and audit directories come from `smartcrop_ftp_config.directories` with ports supplied by `smartcrop_ftp_config.ports.output|audit`; the job can optionally send a copy to the audit channel when configured.
- Usernames/passwords are stored base64 encoded in `smartcrop_ftp_config.credentials`.

### SmartCrop Dump Data (`src/app/smartcrop_dumpdata`)
Dump Data exports ad-hoc CSV snapshots for reporting and auditing.

#### Endpoint

| Method | Path | Purpose | Request / Params | Typical Responses |
| ------ | ---- | ------- | ---------------- | ----------------- |
| POST | `/dumpdata/run?date_range={1-30}` | Generate SmartCrop dump CSVs for downstream reporting. | Query string `date_range` (integer, 1-30 days, default 1) controlling the reporting window. | `{"status": "completed", "files_uploaded": ["Program_20231115120000.csv", ...]}` - filenames are also pushed to the configured SFTP directories (primary and audit). |

#### Workflow Overview
- Configuration merges `smartcrop_dumpdata` (local paths & filenames) with `smartcrop_ftp_config` (shared FTP credentials).
- SQL sources include `vwProgramImage`, `vwAspectRatioImages`, `smartcrop_reports(date_range)`, and `programimage_audit_reports(date_range)`.
- Each CSV is logged and removed locally after successful SFTP upload.
- CSV creation relies on pandas `DataFrame.to_csv`, so column naming and ordering stays consistent with the views/functions exposed by the database.

#### FTP & Storage Notes
- Uses the same SFTP host as Filewatcher/Batch with optional distinct audit port/directory.
- Credentials are decoded from base64 on the fly before opening the Paramiko SFTP session.
- Non-audit exports land in `smartcrop_ftp_config.directories.output`, while audit files route to `directories.audit` (with `ports.audit` if supplied).

#### Tables & Views
- Views/functions: `vwProgramImage`, `vwAspectRatioImages`, `smartcrop_reports`, `programimage_audit_reports`.
- Output filenames are timestamped using the prefix values from configuration (`program`, `aspect`, `summary`, `audit`).

## Coding Style & Naming
- Python 3.12, 4-space indent, type hints encouraged.
- Ruff in `pyproject.toml` (line length 88, `target-version = py312`).
- Prefer Black defaults; keep line length consistent with Ruff (88).
- Naming: `snake_case` files/functions, `PascalCase` classes, `UPPER_SNAKE_CASE` constants.
- Keep handlers thin; business logic in `src/app/**/core/`.

## Testing Guidelines
- Use pytest; place tests under `src/tests/` named `test_*.py`.
- Add unit tests for pure functions and handlers; mock I/O, network, AWS.
- Aim for solid coverage on changed code; include error-path tests.
- Run locally with `pytest -q` before submitting.

## Commit & Pull Requests
- Conventional Commits: `feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`.
- Commits: imperative subject, concise body when needed.
- PRs: clear description, link issues, outline tests, include example requests/responses for new endpoints.

## Security & Config
- Configuration loads from `env.yml` and `src/settings/config.yml`. Do not commit secrets; use env vars for sensitive values.
- Set `DEPLOYMENT_CONFIG__SERVER` to `dev` (local) or `aws` (prod).
- Review logs under `logs/`; avoid uploading real data to the repo.


## folder structure
```
tivo-smartcrop-python
|   .venv
|   .vscode
|   logs
|   secrets
|   src
|   |   app
|   |   |   |   smartcrop
|   |   auth
|   |   |   __pycache__
|   |   +-- auth.py
|   |   cloud_services
|   |   |   aws
|   |   |   |   __pycache__
|   |   |   +-- aws_wrapper.py
|   |   |   +-- dynamodb_utils.py
|   |   |   +-- storage_utils.py
|   |   common
|   |   |   __pycache__
|   |   +-- common.py
|   |   +-- context.py
|   |   +-- exceptions.py
|   |   +-- responses.py
|   |   +-- traceback_utils.py
|   |   +-- validators.py
|   |   core
|   |   |   orchestration
|   |   |   |   __pycache__
|   |   |   +-- api_orchestrator.py
|   |   |   +-- __init__.py
|   |   |   __pycache__
|   |   +-- env_loader.py
|   |   +-- log.py
|   |   data
|   |   |
|   |   db
|   |   |   postgresql
|   |   |   |   __pycache__
|   |   |   +-- postgresql.py
|   |   |   +-- schema.sql
|   |   devops
|   |   |   scripts
|   |   |   +-- add_semantic_ver_tag.sh
|   |   |   +-- format_and_lint.sh
|   |   |   +-- reset_dev_env__linux.sh
|   |   |   +-- reset_dev_env__windows.sh
|   |   |   +-- tree_view_powershell.ps1
|   |   docs
|   |   |   api_documentation
|   |   handlers
|   |   |   __pycache__
|   |   +-- generic_handlers.py
|   |   settings
|   |   |   __pycache__
|   |   +-- aws_config.py
|   |   +-- config.py
|   |   +-- config.yml
|   |   tests
|   |   |   aws
|   |   |   +-- test_dynamodb.py
|   |   +-- conftest.py
|   |   +-- standalone_calls.py
|   |   +-- test_logging.py
|   |   +-- test_transaction.py
|   |   utils
|   |   |   __pycache__
|   |   +-- transaction.py
|   |   +-- utils.py
+-- .eslintrc.yml
+-- Api-Dockerfile
+-- env.yml
+-- main.py
+-- package-lock.json
+-- pyproject.toml
+-- README.md
+-- start_app.py
```

Key Directories:

- **app/**: Application-specific modules

- **auth/**: Authentication and authorization logic
- **cloud_services/**: Cloud service integrations

  - **aws/**: AWS service wrappers and utilities (S3, DynamoDB, SQS)

- **common/**: Global shared utilities

  - Exception handling
  - Request context management
  - Response formatting
  - Input validation

- **core/**: Core system components

  - **orchestration/**: API workflow orchestration and management
  - Environment configuration
  - Logging system

- **data/**: Data resources and files

  - **parquet/**: Parquet format data storage

- **db/**: Database operations

  - **postgresql/**: PostgreSQL integration and queries

- **devops/**: DevOps utilities

  - **release_notes/**: Release notes generation utilities
  - **scripts/**: Automation and maintenance scripts

- **docs/**: Documentation

  - **api_documentation/**: API specifications and guides
  - Implementation details
  - Deployment guides

- **handlers/**: Generic request handlers

- **settings/**: Global application configuration
- **tests/**: Test suites and utilities

  - **aws/**: AWS-specific test modules

- **utils/**: General utility functions

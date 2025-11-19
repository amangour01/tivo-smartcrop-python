"""SmartCrop Filewatcher package.

Provides ingestion services that download files from S3/SFTP/local, parse
provider-specific Excel layouts, and persist rows into PostgreSQL. Also hosts
the batch export workflow that generates CSV manifests for downstream delivery.

Subpackages:
- common: App-specific constants and data models
- utils: Excel parsing helpers
- core: Orchestration, data services, transport logic, and provider readers
- handlers: FastAPI routers to trigger ingestion and batch export
"""

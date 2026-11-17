# Wasl

Wasl is a full-stack commerce platform for managing stores, products, orders, customers, coupons, analytics, and AI-assisted workflows. The project includes a FastAPI backend, seller and admin web frontends, a mobile app, and operational tooling for database backup and restore.

## Overview

This repository brings together the core platform components:

- Backend API: FastAPI application for admin, seller, and customer features
- Admin frontend: web dashboard for store operations and management
- Seller frontend: storefront management portal for sellers
- Mobile app: Expo-based customer-facing mobile experience
- Data & operations: Alembic migrations, backup/restore tooling, and deployment support

## Architecture

```text
wasl/
├── backend/          # FastAPI API server and business logic
├── frontend/
│   ├── admin/        # Admin web app
│   └── seller/       # Seller web app
├── mobile/           # Expo React Native app
├── migration/        # Database migration-related assets
├── backup/           # Automated DB backup and restore tooling
├── tools/            # Utility scripts and operational helpers
├── tests/            # Test suite
├── Dockerfile        # Container definition
├── alembic.ini       # Alembic configuration
├── requirements.txt  # Python dependencies
├── requirements-dev.txt
├── pyproject.toml    # Python tooling configuration
├── .gitignore
├── .dockerignore
├── .railwayignore
└── README.md
```

## Main Features

- Store and seller management
- Product catalog and inventory workflows
- Customer authentication and account flows
- Order management and fulfillment
- Coupon and promotions support
- Security and access controls
- AI chat and media-related features
- Admin analytics and activity monitoring
- Push notifications and delivery-related functionality
- Backup and restore automation for PostgreSQL databases

## Technology Stack

### Backend
- Python 3.13
- FastAPI
- PostgreSQL
- Alembic
- Pydantic / Python typing
- Security middleware and request validation

### Frontend
- Static web apps under `frontend/admin` and `frontend/seller`
- Browser-based management interfaces

### Mobile
- React Native
- Expo
- Expo Router
- Native mobile UI and device integrations

## Local Development

### Prerequisites

- Python 3.13+
- pip
- PostgreSQL
- Node.js and npm (for the mobile app and frontend tooling)

### 1) Set up the backend

```bash
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Start the API locally:

```bash
uvicorn backend.main:app --reload
```

The app exposes health endpoints such as:

- `/health`
- `/health/database`

### 2) Run database migrations

```bash
alembic upgrade head
```

### 3) Run the web apps

Open the apps in their respective directories:

```bash
cd frontend/admin
# run the admin web app according to the local setup for that project
```

```bash
cd frontend/seller
# run the seller web app according to the local setup for that project
```

### 4) Run the mobile app

```bash
cd mobile
npm install
npx expo start
```

## Environment and Production Notes

The project includes security protections and environment-specific behavior, including:

- CORS configuration for approved frontend origins
- Origin checks for production traffic
- Optional API docs availability in local/test environments
- Database-backed startup checks
- Backup and restore automation for production data safety

If you are deploying to Railway or similar infrastructure, ensure required environment variables are set before starting the application.

## Testing

Run tests from the repository root:

```bash
pytest
```

If the repo uses additional test tooling in specific modules or scripts, they should be run in the relevant service folders.

## Backup and Restore

The repository includes operational tooling for PostgreSQL backup and restore under the `backup/` and `tools/` directories. This is intended to protect production data and provide recovery workflows.

For more details, see:

- `backup/README.md`
- `tools/`

## Repository Structure Notes

- `backend/`: main business logic and API routes
- `frontend/admin/`: admin management UI
- `frontend/seller/`: seller operations UI
- `mobile/`: mobile customer experience
- `migration/`: migration assets in support of database changes
- `backup/`: backup automation and restore workflow
- `tests/`: validation and regression coverage

## Contributing

Contributions are welcome. When working on the project:

1. Create a feature branch
2. Keep changes focused and well-tested
3. Update any relevant docs for new setup or behavior
4. Validate the affected services before submitting a PR

## License

This project does not currently declare a repository license in the root README. If you plan to distribute or publish the project publicly, add the appropriate license file and mention it here.

## Project Status

Wasl is actively structured as a multi-surface commerce platform with backend, web, and mobile capabilities. It is designed to support both business operations and customer-facing experiences within a single codebase.

---

For more details, explore the individual directories and service-specific docs inside the repository.

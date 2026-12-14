def test_api_schema_marks_only_login_refresh_health_public() -> None:
    from api.urls import api

    schema = api.get_openapi_schema()
    public = {
        ("/api/v1/auth/login", "post"),
        ("/api/v1/auth/refresh", "post"),
        ("/api/v1/health", "get"),
    }
    for path, methods in schema["paths"].items():
        for method, operation in methods.items():
            if (path, method) in public:
                assert not operation.get("security")
            else:
                assert operation.get("security"), f"Unprotected operation: {method} {path}"

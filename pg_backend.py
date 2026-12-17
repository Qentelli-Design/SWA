def pg_connect(role="reader"):
    import psycopg2

    try:
        return psycopg2.connect(**pg_settings(role))

    except psycopg2.Error:
        if role == "reader":
            raise ValueError(
                "Live dashboard data is temporarily unavailable. "
                "Please try again later."
            ) from None

        raise ValueError(
            "PostgreSQL connection failed for the loader account. "
            "Check the service, host, database name and credentials."
        ) from None
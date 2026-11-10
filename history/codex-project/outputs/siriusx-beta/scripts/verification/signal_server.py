"""PID-1 active callback signal probe using only installed wheel orchestration."""
if __name__ == "__main__":
    # Match the production CLI bootstrap: spawned workers must not replay the
    # ASGI/testing imports before entering their isolated worker function.
    import uvicorn
    from artifact_probe import gateway
    from siriusx_optimizer.operational_logging import configure_logging
    from artifact_plugins import sleep_candidates
    configure_logging()
    app, pipeline, observed = gateway(candidates=sleep_candidates)
    @app.get("/test/state")
    async def state():
        return {"active": pipeline.callback_supervisor.stats()["callbacks_started"]}
    uvicorn.run(app, host="0.0.0.0", port=8080, workers=1, log_config=None, access_log=False,
        timeout_graceful_shutdown=5)

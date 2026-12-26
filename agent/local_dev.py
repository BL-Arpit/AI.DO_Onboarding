from fastapi import FastAPI
from main import app, startup

local = FastAPI(
    title="AIDO API",
    version="1.0.0",
    lifespan=lambda _: startup(app)
)

local.openapi = app.openapi
local.mount("/", app)

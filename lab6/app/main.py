"""FastAPI application entry point."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from strawberry.fastapi import GraphQLRouter

from app import db
from app.schema import get_context, schema


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.create_tables()
    yield
    await db.dispose_engine()


app = FastAPI(title="LR6 GraphQL Food Delivery", lifespan=lifespan)
app.include_router(
    GraphQLRouter(
        schema,
        context_getter=get_context,
        graphql_ide="graphiql",
    ),
    prefix="/graphql",
)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}

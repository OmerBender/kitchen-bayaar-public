from fastapi import APIRouter

from app.api.v1 import admin, analytics, auth, documents, health, orders, product_requests, products

api_router = APIRouter()
api_router.include_router(analytics.router)
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(admin.router)
api_router.include_router(products.router)
api_router.include_router(product_requests.router)
api_router.include_router(orders.router)
api_router.include_router(documents.router)

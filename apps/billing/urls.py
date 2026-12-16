from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.billing import parent_views, views

router = DefaultRouter()
router.register("fee-items", views.FeeItemViewSet, basename="fee-item")
router.register("child-fees", views.ChildFeeViewSet, basename="child-fee")
router.register("invoices", views.InvoiceViewSet, basename="invoice")

urlpatterns = [
    path("my/invoices/", views.MyInvoicesView.as_view(), name="my-invoices"),
    path("my/invoices/<uuid:pk>/pdf-link/", parent_views.MyInvoicePdfLinkView.as_view(), name="my-invoice-pdf-link"),
    path("public/invoices/<str:token>/", views.public_invoice_pdf, name="public-invoice-pdf"),
    *router.urls,
]

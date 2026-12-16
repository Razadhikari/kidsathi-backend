from django.core import signing
from django.urls import reverse
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, views
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from apps.billing.models import Invoice
from apps.billing.services import LINK_SALT


class PdfLinkSerializer(serializers.Serializer):
    pdf_url = serializers.URLField()


class MyInvoicePdfLinkView(views.APIView):
    """Parents: a signed link that opens the PDF bill/receipt of one of their own children's invoices.

    The link is built from the address the app used, so it also works from the Android emulator.
    """

    @extend_schema(responses=PdfLinkSerializer)
    def get(self, request, pk):
        invoice = (
            Invoice.objects.filter(pk=pk, child__guardian_links__user=request.user, school__is_active=True)
            .exclude(status=Invoice.Status.CANCELLED)
            .first()
        )
        if invoice is None:
            raise NotFound("Invoice not found.")
        token = signing.dumps(str(invoice.id), salt=LINK_SALT)
        path = reverse("public-invoice-pdf", kwargs={"token": token})
        return Response({"pdf_url": request.build_absolute_uri(path)})

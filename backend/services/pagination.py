"""Pagination DRF de GeoNearby."""

from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response


class StandardResultsPagination(PageNumberPagination):
    """
    Pagination par numéro de page, avec taille ajustable par le client.

    Le paramètre ``page_size`` permet au frontend de demander plus de résultats
    dans la liste latérale, tout en restant borné par ``max_page_size``.
    """

    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 200

    def get_paginated_response(self, data) -> Response:
        """Ajoute le nombre total d'éléments en plus du format DRF standard."""
        return Response(
            {
                "count": self.page.paginator.count,
                "num_pages": self.page.paginator.num_pages,
                "current_page": self.page.number,
                "next": self.get_next_link(),
                "previous": self.get_previous_link(),
                "results": data,
            }
        )

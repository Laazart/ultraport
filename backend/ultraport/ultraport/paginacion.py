from rest_framework.pagination import PageNumberPagination


class PaginacionConTotales(PageNumberPagination):
    """Paginación por ?page=N que agrega `total_paginas` y `pagina` a la respuesta."""
    page_size = 20

    def get_paginated_response(self, data):
        response = super().get_paginated_response(data)
        response.data['total_paginas'] = self.page.paginator.num_pages
        response.data['pagina'] = self.page.number
        return response

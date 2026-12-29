from django.urls import path

from . import pages

urlpatterns = [
    path("transactions/", pages.transactions, name="transactions"),
    path("transactions/<int:pk>/edit/", pages.edit_transaction, name="edit-transaction"),
    path("transactions/<int:pk>/delete/", pages.delete_transaction, name="delete-transaction"),
    path("summary/", pages.summary, name="summary"),
]

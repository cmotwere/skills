"""Sample models used by the data-dictionary self-test."""
from django.conf import settings
from django.db import models


class Customer(models.Model):
    """A person who buys from the shop."""

    TIERS = [("BRZ", "Bronze"), ("SLV", "Silver"), ("GLD", "Gold")]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True)
    first_name = models.CharField(max_length=60)
    last_name = models.CharField(max_length=60)
    email = models.EmailField(unique=True)
    city = models.CharField(max_length=80, blank=True, help_text="City used for delivery zones")
    loyalty_tier = models.CharField(max_length=3, choices=TIERS, default="BRZ")
    created_at = models.DateTimeField(auto_now_add=True)


class Product(models.Model):
    sku = models.CharField("Stock keeping unit", max_length=20, unique=True)
    name = models.CharField(max_length=120)
    unit_price = models.DecimalField(max_digits=8, decimal_places=2)
    is_active = models.BooleanField(default=True)


class Order(models.Model):
    """One purchase of one product."""

    class Status(models.TextChoices):
        PAID = "paid", "Paid"
        SHIPPED = "shipped", "Shipped"
        REFUNDED = "refunded", "Refunded"

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="orders")
    product = models.ForeignKey("Product", on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField(default=1)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PAID)
    discount_pct = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    ordered_at = models.DateTimeField()

    class Meta:
        db_table = "shop_orders"

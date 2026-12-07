# Sample API code with planted problems, used by selftest.py. Not a real application.
import random

import jwt
import requests
from django.http import FileResponse, HttpResponse

from .models import Order

AWS_ACCESS_KEY_ID = "AKIAIOSFODNN7EXAMPLE"


def create_order(request):
    return Order.objects.create(**request.POST.dict())


def list_orders(request):
    return Order.objects.filter(**request.GET.dict())


def preview(request):
    return requests.get(request.GET["url"], timeout=5).text


def download(request):
    return FileResponse(open("/srv/exports/" + request.GET["name"], "rb"))


def hello(request):
    return HttpResponse(f"<h1>Hello {request.GET.get('name')}</h1>")


def partner_feed(request):
    return requests.get("https://partner.example.com/feed", verify=False, timeout=5).json()


def reset_code():
    reset_token = "".join(random.choice("0123456789") for _ in range(6))
    return reset_token


def read_token(token):
    return jwt.decode(token, options={"verify_signature": False})

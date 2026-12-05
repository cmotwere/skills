# Sample views with planted problems, used by selftest.py.
import pickle
import subprocess

from django.db import connection
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import redirect
from django.utils.safestring import mark_safe
from django.views.decorators.csrf import csrf_exempt

SHIPPING_API_KEY = "demo-shipping-key-not-real-42"


@csrf_exempt
def webhook(request):
    data = pickle.loads(request.body)
    return JsonResponse({"ok": bool(data)})


def search(request):
    term = request.GET.get("q", "")
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT id, name FROM orders_order WHERE name LIKE '%{term}%'")
        rows = cursor.fetchall()
    return JsonResponse({"rows": rows})


def order_by_id(request, order_id):
    from .models import Order
    return Order.objects.raw("SELECT * FROM orders_order WHERE id = %s" % order_id)


def banner(request):
    return mark_safe(request.GET.get("msg", ""))


def export(request):
    subprocess.run("zip orders.zip " + request.GET.get("name", "x"), shell=True)
    return redirect(request.GET.get("next", "/"))


def done(request):
    return HttpResponseRedirect(request.GET["next"])


def safe_query(request, order_id):
    with connection.cursor() as cursor:
        cursor.execute("SELECT id FROM orders_order WHERE id = %s", [order_id])
        return cursor.fetchone()


TABLE = "orders_order"


def search_by_variable(request):
    sql = f"SELECT id FROM orders_order WHERE customer = '{request.GET['c']}'"
    with connection.cursor() as cursor:
        cursor.execute(sql)
        return cursor.fetchall()


def filtered(request):
    sql = "SELECT id FROM orders_order WHERE 1=1"
    status = request.GET.get("status")
    if status:
        sql += " AND status = '" + status + "'"
    with connection.cursor() as cursor:
        cursor.execute(sql)
        return cursor.fetchall()


def by_format(request):
    from .models import Order
    return Order.objects.raw("SELECT * FROM orders_order WHERE ref = '{}'".format(request.GET["ref"]))


def count_rows():
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT COUNT(*) FROM {TABLE}")
        return cursor.fetchone()


def safe_built(request, order_id):
    sql = "SELECT id FROM orders_order WHERE id = %s"
    sql += " AND paid = %s"
    with connection.cursor() as cursor:
        cursor.execute(sql, [order_id, True])
        return cursor.fetchone()

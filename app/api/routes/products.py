from flask import current_app, jsonify, request
from sqlalchemy import or_, text as sql_text

from ..auth import admin_required, current_user
from ..extension import auth, db
from ..models import Product
from ..security_log import security_event
from . import bp, is_number, json_body

MAX_RESULTS = 100


def _contains_pattern(text: str) -> str:
    """Motif LIKE « contient » : %, _ et \\ tapés par l'utilisateur restent des caractères normaux."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


@bp.get("/products")
def list_products():
    raw = request.args.get("q", "", type=str)
    if current_app.config.get("VULN_SQLI") and raw:
        # FAILLE VOLONTAIRE (lab) : requête construite par concaténation de chaînes, donc
        # injectable (sqlmap). Active uniquement si VULN_SQLI=1 ; sinon on garde l'ORM paramétré.
        sql = (
            "SELECT id, name, description, price, stock FROM products "
            "WHERE name LIKE '%" + raw + "%' OR description LIKE '%" + raw + "%' "
            "ORDER BY id LIMIT " + str(MAX_RESULTS)
        )
        rows = db.session.execute(sql_text(sql)).mappings().all()
        return jsonify({"items": [
            {
                "id": row["id"],
                "name": row["name"],
                "description": row["description"],
                "price": float(row["price"]) if row["price"] is not None else None,
                "stock": row["stock"],
            }
            for row in rows
        ]})

    query = raw.strip()[:100]
    stmt = db.select(Product).order_by(Product.id).limit(MAX_RESULTS)
    if query:
        pattern = _contains_pattern(query)
        stmt = stmt.where(
            or_(Product.name.ilike(pattern, escape="\\"), Product.description.ilike(pattern, escape="\\"))
        )
    products = db.session.execute(stmt).scalars().all()
    return jsonify({"items": [product.to_dict() for product in products]})


@bp.get("/products/<int:product_id>")
def get_product(product_id):
    product = db.get_or_404(Product, product_id)
    return jsonify(product.to_dict())


@bp.post("/products")
@auth.login_required
@admin_required
def create_product():
    data = json_body()
    name = data.get("name")
    description = data.get("description", "")
    price = data.get("price")
    stock = data.get("stock", 0)

    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120:
        return jsonify({"error": "name must be 1-120 characters"}), 400
    if not isinstance(description, str) or len(description) > 2000:
        return jsonify({"error": "description must be a string of at most 2000 characters"}), 400
    if not is_number(price) or not 0 <= price <= 1_000_000:
        return jsonify({"error": "price must be a number between 0 and 1000000"}), 400
    if not isinstance(stock, int) or isinstance(stock, bool) or not 0 <= stock <= 1_000_000:
        return jsonify({"error": "stock must be an integer between 0 and 1000000"}), 400

    product = Product(name=name.strip(), description=description, price=round(price, 2), stock=stock)
    db.session.add(product)
    db.session.commit()

    security_event("product_created", status=201, user=current_user().login, target=product.id)
    return jsonify(product.to_dict()), 201


@bp.delete("/products/<int:product_id>")
@auth.login_required
@admin_required
def delete_product(product_id):
    product = db.get_or_404(Product, product_id)
    db.session.delete(product)
    db.session.commit()

    security_event("product_deleted", status=204, user=current_user().login, target=product_id)
    return "", 204

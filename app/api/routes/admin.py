from flask import jsonify

from ..auth import admin_required, current_user
from ..extension import auth, db
from ..models import ROLES, Note, User
from ..security_log import security_event
from . import bp, json_body


@bp.get("/admin/users")
@auth.login_required
@admin_required
def list_users():
    note_counts = dict(
        db.session.execute(db.select(Note.owner_id, db.func.count(Note.id)).group_by(Note.owner_id)).all()
    )
    users = db.session.execute(db.select(User).order_by(User.id)).scalars().all()
    return jsonify({
        "items": [{**user.to_dict(), "notes": note_counts.get(user.id, 0)} for user in users]
    })


@bp.patch("/admin/users/<int:user_id>")
@auth.login_required
@admin_required
def update_user_role(user_id):
    admin = current_user()
    user = db.get_or_404(User, user_id)
    role = json_body().get("role")

    if role not in ROLES:
        return jsonify({"error": f"role must be one of: {', '.join(ROLES)}"}), 400
    if user.id == admin.id:
        return jsonify({"error": "you cannot change your own role"}), 400

    if user.role != role:
        user.role = role
        db.session.commit()
        security_event("role_changed", status=200, user=admin.login, target=f"{user.login}:{role}")
    return jsonify(user.to_dict())


@bp.delete("/admin/users/<int:user_id>")
@auth.login_required
@admin_required
def delete_user(user_id):
    admin = current_user()
    user = db.get_or_404(User, user_id)

    if user.id == admin.id:
        return jsonify({"error": "you cannot delete your own account"}), 400

    login = user.login
    db.session.delete(user)
    db.session.commit()

    security_event("user_deleted", status=204, user=admin.login, target=login)
    return "", 204

from flask import current_app, jsonify

from ..auth import current_user
from ..extension import auth, db
from ..models import Note
from ..security_log import security_event
from . import bp, json_body


def _get_accessible_note(note_id):
    """Renvoie la note si l'utilisateur courant en est le propriétaire ou est admin.

    La note d'un autre utilisateur est traitée comme inexistante (404), pour ne pas révéler
    quels identifiants existent, mais la tentative est journalisée pour Wazuh.
    """
    user = current_user()
    note = db.session.get(Note, note_id)
    if note is None:
        return None, (jsonify({"error": "note not found"}), 404)
    # FAILLE VOLONTAIRE (lab) : si VULN_IDOR, aucun contrôle de propriété -> IDOR
    # (lecture/suppression des notes de n'importe quel utilisateur par son id).
    if current_app.config.get("VULN_IDOR"):
        return note, None
    if note.owner_id != user.id and not user.is_admin:
        security_event("access_denied", status=404, user=user.login, target=f"note:{note_id}")
        return None, (jsonify({"error": "note not found"}), 404)
    return note, None


@bp.get("/notes")
@auth.login_required
def list_notes():
    user = current_user()
    notes = db.session.execute(
        db.select(Note).where(Note.owner_id == user.id).order_by(Note.id)
    ).scalars().all()
    return jsonify({"items": [note.to_dict() for note in notes]})


@bp.post("/notes")
@auth.login_required
def create_note():
    data = json_body()
    title = data.get("title")
    content = data.get("content", "")

    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 200:
        return jsonify({"error": "title must be 1-200 characters"}), 400
    if not isinstance(content, str) or len(content) > 5000:
        return jsonify({"error": "content must be a string of at most 5000 characters"}), 400

    note = Note(owner=current_user(), title=title.strip(), content=content)
    db.session.add(note)
    db.session.commit()
    return jsonify(note.to_dict()), 201


@bp.get("/notes/<int:note_id>")
@auth.login_required
def get_note(note_id):
    note, error = _get_accessible_note(note_id)
    if error:
        return error
    return jsonify(note.to_dict())


@bp.delete("/notes/<int:note_id>")
@auth.login_required
def delete_note(note_id):
    note, error = _get_accessible_note(note_id)
    if error:
        return error
    db.session.delete(note)
    db.session.commit()
    return "", 204

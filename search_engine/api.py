from flask import Blueprint, Flask, jsonify, request

from . import service
from .contracts import SearchRequestError

blueprint = Blueprint("search_v2", __name__)


@blueprint.route("/v2/search", methods=["POST"])
def v2_search():
    body = request.get_json(silent=True)
    if body is None:
        return jsonify({"error": "JSON body required"}), 400
    try:
        return jsonify(service.search(body))
    except SearchRequestError as exc:
        return jsonify({"error": str(exc)}), 400


@blueprint.route("/v2/search/health", methods=["GET"])
def v2_health():
    eng = service.get_engine()
    return jsonify({"status": "ok", "places": len(eng.df), "version": eng.built_version,
                    "semantic_backends": eng.semantic_backends})


def create_app():
    app = Flask(__name__)
    app.config["JSON_AS_ASCII"] = False
    app.json.ensure_ascii = False
    app.register_blueprint(blueprint)
    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5002, debug=False)

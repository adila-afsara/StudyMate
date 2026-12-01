"""StudyMate Learning Games: Django page, Gemini-backed rounds, and server grading.

Install as courses/game_views.py. Uses the existing GameAttempt model and
courses/game_utils.py; does not change chatbot, quizzes, or flashcards.
"""
import json
import logging
import secrets
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST
from google.genai.errors import ClientError, ServerError

from .game_utils import generate_game
from .models import CourseMaterial, GameAttempt

logger = logging.getLogger(__name__)
SESSION_KEY = "studymate_active_game_v1"


def _read_json(request):
    try:
        data = json.loads(request.body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("Invalid JSON request.")
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object.")
    return data


@login_required
@ensure_csrf_cookie
def games_page(request):
    return render(request, "StudyMate_games.html")


@login_required
@require_GET
def game_materials(request):
    """Only indexed materials owned by the current student."""
    materials = []
    queryset = CourseMaterial.objects.select_related("course").filter(
        course__user=request.user
    ).order_by("course__course_name", "title")
    for material in queryset:
        folder = Path(settings.BASE_DIR) / "faiss_indexes" / f"material_{material.pk}"
        if (folder / "index.faiss").is_file() and (folder / "chunks.json").is_file():
            materials.append({
                "id": material.pk,
                "title": material.title,
                "course_id": material.course_id,
                "course_name": material.course.course_name,
                "course_code": material.course.course_code,
            })
    return JsonResponse({"materials": materials})


@login_required
@require_POST
def start_game(request):
    """Generate one game round, retaining all answer keys in the session."""
    try:
        data = _read_json(request)
        material_id = data.get("material_id")
        if type(material_id) is not int or material_id <= 0:
            raise ValueError("Select a valid lecture material.")
        game_type = data.get("game_type", "match")
        if game_type not in ("match", "truefalse"):
            raise ValueError("Invalid game type.")
        count = data.get("count", 6)
        if type(count) is not int or count not in (4, 6, 8):
            raise ValueError("Select 4, 6, or 8 questions/pairs.")
        topic = data.get("topic", "All topics")
        if not isinstance(topic, str) or len(topic) > 255:
            raise ValueError("Invalid topic.")
        timed = data.get("timed", False)
        if type(timed) is not bool:
            raise ValueError("Invalid timer setting.")
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    material = CourseMaterial.objects.select_related("course").filter(
        pk=material_id, course__user=request.user
    ).first()
    if material is None:
        return JsonResponse({"error": "Lecture material not found."}, status=404)

    folder = Path(settings.BASE_DIR) / "faiss_indexes" / f"material_{material.pk}"
    chunks_file = folder / "chunks.json"
    if not (folder / "index.faiss").is_file() or not chunks_file.is_file():
        return JsonResponse({"error": "Please index this lecture first."}, status=400)
    try:
        with chunks_file.open("r", encoding="utf-8") as handle:
            chunks = json.load(handle)
        if not isinstance(chunks, list) or not chunks or not all(
            isinstance(x, str) and x.strip() for x in chunks
        ):
            raise ValueError("Invalid indexed lecture content.")
        generated = generate_game(chunks, game_type=game_type, count=count, topic=topic)
    except ServerError:
        return JsonResponse({"error": "Gemini is temporarily busy. Please retry."}, status=503)
    except ClientError:
        return JsonResponse({"error": "Gemini could not process the request. Check API access."}, status=502)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except Exception:
        logger.exception("Game generation failed")
        return JsonResponse({"error": "Unable to generate a game right now."}, status=500)

    round_id = secrets.token_urlsafe(18)
    items = generated["questions"]
    state = {
        "round_id": round_id, "material_id": material.pk, "game_type": game_type,
        "topic": topic.strip() or "All topics", "timed": timed,
        "started_at": timezone.now().isoformat(), "items": items,
    }
    request.session[SESSION_KEY] = state
    request.session.modified = True

    if game_type == "match":
        # Random non-predictable card identifiers; matching IDs never reveal pairs.
        cards = []
        for index, item in enumerate(items):
            cards.extend([
                {"id": secrets.token_urlsafe(9), "side": "term", "text": item["term"], "index": index},
                {"id": secrets.token_urlsafe(9), "side": "definition", "text": item["definition"], "index": index},
            ])
        # The card ID-to-answer mapping is server-side; remove internal index from response.
        state["card_map"] = {card["id"]: {"index": card["index"], "side": card["side"]} for card in cards}
        request.session[SESSION_KEY] = state
        from random import SystemRandom
        SystemRandom().shuffle(cards)
        public = [{"id": card["id"], "side": card["side"], "text": card["text"]} for card in cards]
        return JsonResponse({"success": True, "round_id": round_id, "game_type": game_type,
                             "material_title": material.title, "total_questions": len(items),
                             "time_limit_seconds": 120 if timed else 0, "cards": public})

    return JsonResponse({"success": True, "round_id": round_id, "game_type": game_type,
                         "material_title": material.title, "total_questions": len(items),
                         "time_limit_seconds": 120 if timed else 0,
                         "questions": [{"id": i, "statement": item["statement"]}
                                       for i, item in enumerate(items)]})


@login_required
@require_POST
def check_game_move(request):
    """Check one selected pair without exposing the complete answer key."""
    try:
        data = _read_json(request)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    state = request.session.get(SESSION_KEY)
    if (not isinstance(state, dict) or
            data.get("round_id") != state.get("round_id") or
            state.get("game_type") != "match"):
        return JsonResponse({"error": "No matching active Match round."}, status=400)

    card_ids = data.get("card_ids")
    if (not isinstance(card_ids, list) or len(card_ids) != 2 or
            not all(isinstance(value, str) for value in card_ids) or
            card_ids[0] == card_ids[1]):
        return JsonResponse({"error": "Select two different cards."}, status=400)

    card_map = state.get("card_map", {})
    first, second = (card_map.get(value) for value in card_ids)
    if first is None or second is None:
        return JsonResponse({"error": "Unknown card. Please restart the game."}, status=400)

    return JsonResponse({
        "is_match": first["index"] == second["index"] and first["side"] != second["side"]
    })


@login_required
@require_POST
def submit_game(request):
    """Grade the saved round on the server and persist a GameAttempt once."""
    try:
        data = _read_json(request)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    state = request.session.get(SESSION_KEY)
    if not isinstance(state, dict) or data.get("round_id") != state.get("round_id"):
        return JsonResponse({"error": "No matching active round. Start a new game."}, status=400)

    material = CourseMaterial.objects.filter(pk=state["material_id"], course__user=request.user).first()
    if material is None:
        return JsonResponse({"error": "Course material is no longer available."}, status=404)
    items = state["items"]
    total = len(items)
    started_at = datetime.fromisoformat(state["started_at"])
    elapsed = max(0, int((timezone.now() - started_at).total_seconds()))
    # A small grace period allows the browser to send its completed round.
    expired = bool(state["timed"] and elapsed > 125)
    if expired:
        return JsonResponse({"error": "The 120-second game limit expired. Start again."}, status=400)

    correct = 0
    moves = 0
    feedback = []
    if state["game_type"] == "truefalse":
        answers = data.get("answers")
        if not isinstance(answers, list) or len(answers) != total or not all(type(a) is bool for a in answers):
            return JsonResponse({"error": "Submit one True/False answer for each statement."}, status=400)
        correct = sum(a == item["answer"] for a, item in zip(answers, items))
        feedback = [{"correct_answer": item["answer"], "explanation": item["explanation"],
                     "is_correct": answer == item["answer"]}
                    for answer, item in zip(answers, items)]
        score = Decimal(correct * 100) / Decimal(total)
    else:
        # Each move is a click pair [card_id, card_id]. Count actual attempted matches.
        attempts = data.get("moves")
        card_map = state.get("card_map", {})
        if not isinstance(attempts, list) or not 1 <= len(attempts) <= 300:
            return JsonResponse({"error": "Submit the recorded matching moves."}, status=400)
        matched_pairs = set()
        for attempt in attempts:
            if not isinstance(attempt, list) or len(attempt) != 2 or not all(isinstance(x, str) for x in attempt):
                return JsonResponse({"error": "Invalid matching move."}, status=400)
            first, second = (card_map.get(x) for x in attempt)
            if first is None or second is None or attempt[0] == attempt[1]:
                return JsonResponse({"error": "Unknown matching card."}, status=400)
            if first["index"] in matched_pairs or second["index"] in matched_pairs:
                return JsonResponse({"error": "Already matched cards cannot be selected again."}, status=400)
            if first["index"] == second["index"] and first["side"] != second["side"]:
                matched_pairs.add(first["index"])
        if len(matched_pairs) != total:
            return JsonResponse({"error": "All matching pairs must be completed before submission."}, status=400)
        correct = total
        moves = len(attempts)
        score = Decimal(total * 100) / Decimal(moves)

    score = min(Decimal("100"), score).quantize(Decimal("0.01"))
    attempt = GameAttempt.objects.create(
        user=request.user, course=material.course, game_type=state["game_type"],
        topic=state["topic"], score=score, total_questions=total,
        correct_answers=correct, moves=moves, time_taken_seconds=elapsed,
        details={"material_id": material.pk, "material_title": material.title,
                 "timed": state["timed"], "round_id": state["round_id"]},
    )
    del request.session[SESSION_KEY]
    return JsonResponse({"success": True, "attempt_id": attempt.pk,
                         "score": float(attempt.score), "correct_answers": correct,
                         "total_questions": total, "moves": moves,
                         "time_taken_seconds": elapsed, "feedback": feedback})


"""StudyMate learning progress API.

Read-only authenticated progress summaries from real quiz, flashcard,
and learning-game records.
Place this file at courses/progress_views.py.
"""

from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count, Max, Q, Sum
from django.http import JsonResponse
from django.views.decorators.http import require_GET
from django.shortcuts import render

from .models import (
    Course,
    Flashcard,
    FlashcardDeck,
    QuizAttempt,
    QuizResponse,
    GameAttempt,
)


@login_required
@require_GET
def progress_data(request):
    """Return the signed-in student's learning progress as JSON."""
    user = request.user

    completed_attempts = QuizAttempt.objects.filter(
        user=user,
        status="completed",
        score__isnull=False,
    ).select_related("quiz", "quiz__material", "quiz__material__course")

    score_stats = completed_attempts.aggregate(
        completed=Count("id"),
        average_score=Avg("score"),
        best_score=Max("score"),
    )

    completed_count = score_stats["completed"]
    average_score = score_stats["average_score"]
    best_score = score_stats["best_score"]

    # Count answer outcomes from completed attempts only, including partial credit.
    response_stats = QuizResponse.objects.filter(
        attempt__user=user,
        attempt__status="completed",
        attempt__score__isnull=False,
    ).aggregate(
        fully_correct=Count("id", filter=Q(marks_awarded=Decimal("1.00"))),
        partially_correct=Count("id", filter=Q(marks_awarded=Decimal("0.50"))),
        zero_marks=Count("id", filter=Q(marks_awarded=Decimal("0.00"))),
        total_marks=Sum("marks_awarded"),
    )

    decks = FlashcardDeck.objects.filter(user=user)
    cards = Flashcard.objects.filter(deck__user=user)

    card_stats = cards.aggregate(
        total_cards=Count("id"),
        mastered_cards=Count("id", filter=Q(is_known=True)),
        reviewed_cards=Count("id", filter=Q(review_count__gt=0)),
        total_reviews=Sum("review_count"),
    )
    total_cards = card_stats["total_cards"]
    mastered_cards = card_stats["mastered_cards"]
    mastery_percent = round(mastered_cards * 100 / total_cards, 1) if total_cards else 0.0

    history = []
    for attempt in completed_attempts.order_by("-completed_at", "-id")[:50]:
        quiz = attempt.quiz
        course = quiz.material.course
        history.append({
            "attempt_id": attempt.id,
            "quiz_id": quiz.id,
            "quiz_title": quiz.title,
            "course_id": course.id,
            "course_code": course.course_code,
            "course_name": course.course_name,
            "material_title": quiz.material.title,
            "question_type": quiz.question_type,
            "difficulty": quiz.difficulty,
            "total_questions": quiz.total_questions,
            "fully_correct_answers": attempt.correct_answers,
            "score": float(attempt.score),
            "time_taken_seconds": attempt.time_taken_seconds,
            "completed_at": attempt.completed_at.isoformat() if attempt.completed_at else None,
        })

    # Per-course quiz scores exclude in-progress or ungraded attempts.
    course_scores = (
        completed_attempts.values(
            "quiz__material__course_id",
            "quiz__material__course__course_code",
            "quiz__material__course__course_name",
        )
        .annotate(
            quizzes_completed=Count("id"),
            average_score=Avg("score"),
            best_score=Max("score"),
        )
        .order_by("quiz__material__course__course_code")
    )
    by_course = [{
        "course_id": item["quiz__material__course_id"],
        "course_code": item["quiz__material__course__course_code"],
        "course_name": item["quiz__material__course__course_name"],
        "quizzes_completed": item["quizzes_completed"],
        "average_score": round(float(item["average_score"]), 2),
        "best_score": round(float(item["best_score"]), 2),
    } for item in course_scores]

    # Learning-game attempts are separate from quiz attempts.
    # Do not mix matching-efficiency scores into quiz average scores.
    game_attempts = GameAttempt.objects.filter(user=user).select_related("course")
    game_stats = game_attempts.aggregate(
        games_played=Count("id"),
        average_game_score=Avg("score"),
        best_game_score=Max("score"),
        match_games_played=Count("id", filter=Q(game_type="match")),
        truefalse_games_played=Count("id", filter=Q(game_type="truefalse")),
        total_game_time_seconds=Sum("time_taken_seconds"),
    )

    game_history = []
    for attempt in game_attempts.order_by("-created_at", "-id")[:50]:
        game_history.append({
            "attempt_id": attempt.id,
            "game_type": attempt.game_type,
            "game_title": attempt.get_game_type_display(),
            "course_id": attempt.course_id,
            "course_code": attempt.course.course_code if attempt.course else None,
            "course_name": attempt.course.course_name if attempt.course else None,
            "topic": attempt.topic,
            "score": float(attempt.score),
            "correct_answers": attempt.correct_answers,
            "total_questions": attempt.total_questions,
            "moves": attempt.moves,
            "time_taken_seconds": attempt.time_taken_seconds,
            "created_at": attempt.created_at.isoformat(),
        })

    game_course_scores = (
        game_attempts.filter(course__isnull=False)
        .values("course_id", "course__course_code", "course__course_name")
        .annotate(
            games_played=Count("id"),
            average_score=Avg("score"),
            best_score=Max("score"),
        )
        .order_by("course__course_code")
    )
    game_by_course = [{
        "course_id": item["course_id"],
        "course_code": item["course__course_code"],
        "course_name": item["course__course_name"],
        "games_played": item["games_played"],
        "average_score": round(float(item["average_score"]), 2),
        "best_score": round(float(item["best_score"]), 2),
    } for item in game_course_scores]

    return JsonResponse({
        "summary": {
            "courses": Course.objects.filter(user=user).count(),
            "quizzes_completed": completed_count,
            "average_quiz_score": round(float(average_score), 2) if average_score is not None else None,
            "best_quiz_score": round(float(best_score), 2) if best_score is not None else None,
            "flashcard_decks": decks.count(),
            "total_flashcards": total_cards,
            "flashcards_mastered": mastered_cards,
            "flashcards_reviewed": card_stats["reviewed_cards"],
            "total_flashcard_reviews": card_stats["total_reviews"] or 0,
            "flashcard_mastery_percent": mastery_percent,
            "games_played": game_stats["games_played"],
            "average_game_score": round(float(game_stats["average_game_score"]), 2) if game_stats["average_game_score"] is not None else None,
            "best_game_score": round(float(game_stats["best_game_score"]), 2) if game_stats["best_game_score"] is not None else None,
            "match_games_played": game_stats["match_games_played"],
            "truefalse_games_played": game_stats["truefalse_games_played"],
            "total_game_time_seconds": game_stats["total_game_time_seconds"] or 0,
        },
        "answer_breakdown": {
            "fully_correct": response_stats["fully_correct"],
            "partially_correct": response_stats["partially_correct"],
            "zero_marks": response_stats["zero_marks"],
            "total_marks_awarded": float(response_stats["total_marks"] or 0),
        },
        "quiz_history": history,
        "by_course": by_course,
        "game_history": game_history,
        "game_by_course": game_by_course,
    })


@login_required
def progress_page(request):
    return render(request, "StudyMate_progress.html")

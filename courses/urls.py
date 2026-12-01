
from django.urls import path

from . import views
from . import youtube_views
from . import flashcard_views
from . import quiz_views
from . import progress_views
from . import handwritten_views
from . import handwritten_rag_views
from . import game_views



urlpatterns = [

    # ========================================================
    # MY COURSES
    # ========================================================

    path("", views.courses_page, name="courses_page"),

    path("add/", views.add_course, name="add_course"),

    path("list/", views.list_courses, name="list_courses"),

    path("upload/", views.upload_material, name="upload_material"),

    path(
        "course-materials/",
        views.list_course_materials,
        name="list_course_materials"
    ),

    path(
        "materials/",
        views.list_indexed_materials,
        name="list_indexed_materials"
    ),

    # ========================================================
    # CHATBOT
    # ========================================================

    path(
        "ask/",
        views.ask_studymate,
        name="ask_studymate"
    ),

    # ========================================================
    # LANDING PAGE
    # ========================================================

    path(
        "landing/",
        views.landing_page,
        name="landing_page"
    ),

    path(
        "landing-signup/",
        views.landing_signup,
        name="landing_signup"
    ),

    # ========================================================
    # YOUTUBE RECOMMENDATIONS
    # ========================================================

    path(
        "youtube/",
        youtube_views.youtube_recommendations_page,
        name="youtube_recommendations_page"
    ),

    path(
        "youtube/recommend/",
        youtube_views.get_youtube_recommendations,
        name="get_youtube_recommendations"
    ),

    # ========================================================
    # FLASHCARDS
    # ========================================================

    path(
        "flashcards/",
        flashcard_views.flashcards_page,
        name="flashcards_page"
    ),

    path(
        "flashcards/generate/",
        flashcard_views.generate_flashcards_view,
        name="generate_flashcards"
    ),

    path(
        "flashcards/decks/",
        flashcard_views.list_flashcard_decks,
        name="list_flashcard_decks"
    ),

    path(
        "flashcards/decks/<int:deck_id>/delete/",
        flashcard_views.delete_flashcard_deck,
        name="delete_flashcard_deck"
    ),

    path(
        "flashcards/cards/<int:card_id>/progress/",
        flashcard_views.update_flashcard_progress,
        name="update_flashcard_progress"
    ),

    # ========================================================
    # PRACTICE & QUIZ
    # ========================================================

    path(
        "quiz/",
        views.quiz_page,
        name="quiz_page"
    ),

    path(
        "quiz/generate/",
        quiz_views.generate_quiz_view,
        name="generate_quiz"
    ),

    path(
        "quiz/<int:quiz_id>/start/",
        quiz_views.start_quiz_attempt,
        name="start_quiz_attempt"
    ),

    path(
        "quiz/attempt/<int:attempt_id>/submit/",
        quiz_views.submit_quiz_attempt,
        name="submit_quiz_attempt"
    ),

    path(
    "progress/data/",
    progress_views.progress_data,
    name="progress_data"
    ),
    path(
    "progress/",
    progress_views.progress_page,
    name="progress_page"
    ),


# ============================================================
# HANDWRITTEN NOTES - PHASE 1
# ============================================================

path(
    "handwritten/",
    handwritten_views.handwritten_notes_page,
    name="handwritten_notes_page"
),

path(
    "handwritten/extract/",
    handwritten_views.extract_handwritten_notes,
    name="extract_handwritten_notes"
),

# ============================================================
# HANDWRITTEN NOTES - PHASE 2 (RAG)
# ============================================================

path(
    "handwritten/index/",
    handwritten_rag_views.index_handwritten_note,
    name="index_handwritten_note"
),

path(
    "handwritten/notes/",
    handwritten_rag_views.list_handwritten_notes,
    name="list_handwritten_notes"
),

path(
    "handwritten/ask/",
    handwritten_rag_views.ask_handwritten_note,
    name="ask_handwritten_note"
),


# ============================================================
# LEARNING GAMES
# ============================================================

# Games page
path(
    "games/",
    game_views.games_page,
    name="games_page"
),

# Load student's indexed lecture materials
path(
    "games/materials/",
    game_views.game_materials,
    name="game_materials"
),

# Generate a Gemini-powered game
path(
    "games/start/",
    game_views.start_game,
    name="start_game"
),

# Submit answers and save the result
path(
    "games/submit/",
    game_views.submit_game,
    name="submit_game"
),
path(
    "games/check-move/",
    game_views.check_game_move,
    name="check_game_move"
),
]

from django.urls import path

from . import views

app_name = "game"

urlpatterns = [
    path("", views.landing, name="landing"),
    path("salon/", views.accueil, name="accueil"),
    path("inscription/", views.inscription, name="inscription"),
    path("profil/pseudo/", views.modifier_pseudo, name="modifier_pseudo"),
    path("profil/bonus/", views.reclamer_bonus, name="reclamer_bonus"),
    path("profil/supprimer/", views.supprimer_compte, name="supprimer_compte"),
    path("didacticiel/", views.didacticiel, name="didacticiel"),
    path("classement/", views.classement, name="classement"),
    path("boutique/", views.boutique, name="boutique"),
    path("boutique/<str:skin_id>/acheter/", views.boutique_acheter, name="boutique_acheter"),
    path("boutique/<str:skin_id>/choisir/", views.boutique_choisir, name="boutique_choisir"),
    path("parties/nouvelle/", views.creer_partie, name="creer_partie"),
    path("parties/solo/", views.jouer_solo, name="jouer_solo"),
    path("parties/rejoindre-par-code/", views.rejoindre_par_code, name="rejoindre_par_code"),
    path("parties/<int:session_id>/rejoindre/", views.rejoindre_partie, name="rejoindre_partie"),
    path("parties/<int:session_id>/demarrer/", views.demarrer_partie, name="demarrer_partie"),
    path("parties/<int:session_id>/mise/", views.modifier_mise, name="modifier_mise"),
    path("parties/<int:session_id>/", views.table, name="table"),
    path("parties/<int:session_id>/tirer/", views.action_tirer, name="action_tirer"),
    path("parties/<int:session_id>/choisir-joker/", views.action_choisir_joker, name="action_choisir_joker"),
    path("parties/<int:session_id>/rester/", views.action_rester, name="action_rester"),
]

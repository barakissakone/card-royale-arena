from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .game_engine import ActionInterdite, GameEngine, recompense_pour_resultat
from .models import SKINS_BOUTIQUE, Card, GameSession, Player, Profile, bonus_jetons_pour_skin

MISES_AUTORISEES = [50, 100, 250, 500]


def _carte_en_dict(card_id, joueur=None):
    carte = Card.objects.get(id=card_id)
    valeur_affichee = None
    if carte.est_joker and joueur is not None:
        valeur_affichee = joueur.choix_jokers.get(str(card_id))
    return {
        "id": carte.id,
        "code": carte.code,
        "rang": carte.get_rank_display(),
        "rang_code": carte.rank,
        "enseigne": carte.suit,
        "symbole": carte.symbole,
        "est_joker": carte.est_joker,
        "valeur_affichee": valeur_affichee,
    }


def landing(request):
    """Page d'accueil publique. Accessible aussi aux joueurs connectes (via le
    logo ou l'icone Accueil) : pour rejoindre le salon de jeu, il y a l'icone
    "Jouer" dediee dans la barre de navigation."""
    return render(request, "game/landing.html")


def inscription(request):
    if request.method == "POST":
        form = UserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            pseudo = request.POST.get("pseudo", "").strip()[:30]
            profil, _ = Profile.objects.get_or_create(user=user)
            if pseudo:
                profil.pseudo = pseudo
                profil.save(update_fields=["pseudo"])
            login(request, user)
            messages.success(request, f"Bienvenue {profil.nom_affiche}, la table vous attend.")
            return redirect("game:didacticiel")
    else:
        form = UserCreationForm()
    return render(request, "game/inscription.html", {"form": form})


@login_required
def didacticiel(request):
    """Tutoriel interactif anime, propose avant la premiere partie."""
    if request.method == "POST":
        profil, _ = Profile.objects.get_or_create(user=request.user)
        profil.a_vu_tutoriel = True
        profil.save(update_fields=["a_vu_tutoriel"])
        return redirect("game:accueil")
    return render(request, "game/didacticiel.html")


@login_required
@require_POST
def modifier_pseudo(request):
    pseudo = request.POST.get("pseudo", "").strip()[:30]
    profil = request.user.profile
    profil.pseudo = pseudo
    profil.save(update_fields=["pseudo"])
    messages.success(request, "Pseudo mis a jour.")
    return redirect("game:accueil")


@login_required
@require_POST
def reclamer_bonus(request):
    profil = request.user.profile
    if profil.reclamer_bonus():
        messages.success(request, f"+{Profile.BONUS_QUOTIDIEN_JETONS} jetons reclames !")
    elif profil.jetons >= Profile.BONUS_QUOTIDIEN_SEUIL_JETONS:
        messages.error(request, "Le bonus n'est reclamable que si vous manquez de jetons pour jouer.")
    else:
        messages.error(request, "Le bonus n'est pas encore disponible, revenez un peu plus tard.")
    return redirect("game:accueil")


@login_required
def supprimer_compte(request):
    if request.method == "POST":
        from urllib.parse import urlencode

        from django.contrib.auth import logout

        utilisateur = request.user
        pseudo = utilisateur.profile.nom_affiche
        logout(request)
        utilisateur.delete()
        return redirect(f"{reverse('login')}?{urlencode({'compte_supprime': pseudo})}")
    return render(request, "game/supprimer_compte.html", {"profil": request.user.profile})


@login_required
def accueil(request):
    parties_ouvertes = GameSession.objects.filter(statut=GameSession.Statut.EN_ATTENTE)
    mes_parties = (
        GameSession.objects.filter(Q(joueurs__user=request.user) | Q(hote=request.user))
        .exclude(statut=GameSession.Statut.EN_ATTENTE)
        .distinct()[:10]
    )
    return render(
        request,
        "game/accueil.html",
        {
            "parties_ouvertes": parties_ouvertes,
            "mes_parties": mes_parties,
            "profil": request.user.profile,
            "mises_autorisees": MISES_AUTORISEES,
            "bonus_jetons_actif": bonus_jetons_pour_skin(request.user.profile.skin_actif),
        },
    )


@login_required
def classement(request):
    profils = Profile.objects.select_related("user").order_by("-victoires", "-jetons")[:20]
    return render(request, "game/classement.html", {"profils": profils})


@login_required
@require_POST
def creer_partie(request):
    try:
        mise = int(request.POST.get("mise", 100))
    except (TypeError, ValueError):
        mise = 100
    if mise not in MISES_AUTORISEES:
        mise = 100
    if request.user.profile.jetons < mise:
        messages.error(request, "Vous n'avez pas assez de jetons pour cette mise.")
        return redirect("game:accueil")
    session = GameSession.objects.create(hote=request.user, mise=mise)
    Player.objects.create(user=request.user, game_session=session, position=0, mise=mise)
    return redirect("game:table", session_id=session.pk)


@login_required
@require_POST
def jouer_solo(request):
    """Partie immediate, seul face au croupier : pas de salle d'attente, pas de code."""
    try:
        mise = int(request.POST.get("mise", 100))
    except (TypeError, ValueError):
        mise = 100
    if mise not in MISES_AUTORISEES:
        mise = 100
    if request.user.profile.jetons < mise:
        messages.error(request, "Vous n'avez pas assez de jetons pour cette mise.")
        return redirect("game:accueil")
    session = GameSession.objects.create(hote=request.user, mise=mise)
    Player.objects.create(user=request.user, game_session=session, position=0, mise=mise)
    try:
        GameEngine(session).demarrer_partie()
    except ActionInterdite as exc:
        messages.error(request, str(exc))
    return redirect("game:table", session_id=session.pk)


@login_required
@require_POST
def rejoindre_partie(request, session_id):
    session = get_object_or_404(GameSession, pk=session_id)
    if session.statut != GameSession.Statut.EN_ATTENTE:
        if session.joueurs.filter(user=request.user).exists():
            return redirect("game:table", session_id=session.pk)
        messages.error(
            request,
            "Cette partie a deja commence ou est terminee : vous ne pouvez plus la rejoindre.",
        )
        return redirect("game:accueil")
    try:
        mise = int(request.POST.get("mise", session.mise))
    except (TypeError, ValueError):
        mise = session.mise
    if mise not in MISES_AUTORISEES:
        mise = session.mise
    if request.user.profile.jetons < mise:
        messages.error(request, f"Il faut au moins {mise} jetons pour miser ce montant.")
        return redirect("game:table", session_id=session.pk)
    position = session.joueurs.count()
    Player.objects.get_or_create(
        user=request.user, game_session=session, defaults={"position": position, "mise": mise}
    )
    return redirect("game:table", session_id=session.pk)


@login_required
@require_POST
def rejoindre_par_code(request):
    code = request.POST.get("code", "").strip().upper()
    session = GameSession.objects.filter(code=code).first()
    if session is None:
        messages.error(request, "Aucune table ne correspond a ce code.")
        return redirect("game:accueil")
    if session.statut != GameSession.Statut.EN_ATTENTE:
        if session.joueurs.filter(user=request.user).exists():
            return redirect("game:table", session_id=session.pk)
        messages.error(
            request,
            "Cette partie a deja commence ou est terminee : vous ne pouvez plus la rejoindre.",
        )
        return redirect("game:accueil")
    # On ne rejoint pas encore ici : la table affiche un selecteur de mise
    # personnelle, chaque joueur choisit son propre montant avant de confirmer.
    return redirect("game:table", session_id=session.pk)


@login_required
@require_POST
def demarrer_partie(request, session_id):
    session = get_object_or_404(GameSession, pk=session_id, hote=request.user)
    try:
        GameEngine(session).demarrer_partie()
    except ActionInterdite as exc:
        messages.error(request, str(exc))
    return redirect("game:table", session_id=session.pk)


@login_required
@require_POST
def modifier_mise(request, session_id):
    session = get_object_or_404(
        GameSession, pk=session_id, hote=request.user, statut=GameSession.Statut.EN_ATTENTE
    )
    try:
        nouvelle_mise = int(request.POST.get("mise", session.mise))
    except (TypeError, ValueError):
        nouvelle_mise = session.mise
    if nouvelle_mise in MISES_AUTORISEES:
        session.mise = nouvelle_mise
        session.save(update_fields=["mise"])
        messages.success(request, f"Mise mise a jour : {nouvelle_mise} jetons/joueur.")
    return redirect("game:table", session_id=session.pk)


@login_required
def table(request, session_id):
    session = get_object_or_404(GameSession, pk=session_id)
    mon_joueur = session.joueurs.filter(user=request.user).first()

    contexte = {
        "session": session,
        "mon_joueur": mon_joueur,
        "est_hote": session.hote_id == request.user.id,
        "joueurs": session.joueurs_actifs,
        "joueur_courant": session.joueur_courant,
        "profil": request.user.profile,
        "mises_autorisees": MISES_AUTORISEES,
    }

    if session.statut != GameSession.Statut.EN_ATTENTE:
        contexte["main_croupier"] = [_carte_en_dict(cid) for cid in session.main_croupier]
        if mon_joueur:
            contexte["ma_main"] = [_carte_en_dict(cid, mon_joueur) for cid in mon_joueur.main]
            cartes_joker_en_attente = [
                c for c in contexte["ma_main"] if c["est_joker"] and c["valeur_affichee"] is None
            ]
            contexte["joker_en_attente"] = bool(cartes_joker_en_attente)
            if cartes_joker_en_attente:
                contexte["carte_joker_en_attente_id"] = cartes_joker_en_attente[0]["id"]
        for joueur in contexte["joueurs"]:
            joueur.main_visuelle = [_carte_en_dict(cid, joueur) for cid in joueur.main]

        if session.statut == GameSession.Statut.TERMINEE and mon_joueur:
            profil = contexte["profil"]
            nb_joueurs = len(contexte["joueurs"])
            delta_jetons, delta_xp = recompense_pour_resultat(
                mon_joueur.resultat, mon_joueur.mise, bonus_jetons_pour_skin(profil.skin_actif), nb_joueurs
            )
            jetons_avant = profil.jetons - delta_jetons
            xp_avant = max(0, profil.xp - delta_xp)
            niveau_avant = xp_avant // 100 + 1
            contexte["animation_resultat"] = {
                "resultat": mon_joueur.resultat,
                "jetons_avant": jetons_avant,
                "jetons_apres": profil.jetons,
                "xp_avant": xp_avant,
                "xp_apres": profil.xp,
                "xp_gagne": delta_xp,
                "a_monte_de_niveau": profil.niveau > niveau_avant,
                "nouveau_niveau": profil.niveau,
                "nb_joueurs": nb_joueurs,
            }

    return render(request, "game/table.html", contexte)


@login_required
@require_POST
def action_tirer(request, session_id):
    session = get_object_or_404(GameSession, pk=session_id)
    joueur = get_object_or_404(Player, game_session=session, user=request.user)
    try:
        GameEngine(session).tirer(joueur)
    except ActionInterdite as exc:
        return JsonResponse({"ok": False, "erreur": str(exc)}, status=400)
    return JsonResponse({"ok": True, "redirect": True})


@login_required
@require_POST
def action_choisir_joker(request, session_id):
    session = get_object_or_404(GameSession, pk=session_id)
    joueur = get_object_or_404(Player, game_session=session, user=request.user)
    try:
        carte_id = int(request.POST.get("carte_id"))
        valeur = int(request.POST.get("valeur"))
    except (TypeError, ValueError):
        return JsonResponse({"ok": False, "erreur": "Requete invalide."}, status=400)
    try:
        GameEngine(session).choisir_valeur_joker(joueur, carte_id, valeur)
    except ActionInterdite as exc:
        return JsonResponse({"ok": False, "erreur": str(exc)}, status=400)
    return JsonResponse({"ok": True, "redirect": True})


@login_required
def boutique(request):
    profil = request.user.profile
    articles = []
    for skin in SKINS_BOUTIQUE:
        articles.append(
            {
                **skin,
                "possede": profil.possede_skin(skin["id"]),
                "actif": profil.skin_actif == skin["id"],
            }
        )
    return render(request, "game/boutique.html", {"articles": articles, "profil": profil})


@login_required
@require_POST
def boutique_acheter(request, skin_id):
    skin = next((s for s in SKINS_BOUTIQUE if s["id"] == skin_id), None)
    if skin is None:
        messages.error(request, "Cet objet n'existe pas.")
        return redirect("game:boutique")
    profil = request.user.profile
    if profil.possede_skin(skin_id):
        messages.info(request, "Vous possedez deja cet objet.")
        return redirect("game:boutique")
    if profil.jetons < skin["prix"]:
        messages.error(request, "Vous n'avez pas assez de jetons pour cet objet.")
        return redirect("game:boutique")
    profil.jetons -= skin["prix"]
    profil.skins_debloques = [*profil.skins_debloques, skin_id]
    profil.save(update_fields=["jetons", "skins_debloques"])
    messages.success(request, f"{skin['nom']} debloque !")
    return redirect("game:boutique")


@login_required
@require_POST
def boutique_choisir(request, skin_id):
    profil = request.user.profile
    if not profil.possede_skin(skin_id):
        messages.error(request, "Vous ne possedez pas encore cet objet.")
        return redirect("game:boutique")
    profil.skin_actif = skin_id
    profil.save(update_fields=["skin_actif"])
    return redirect("game:boutique")


@login_required
@require_POST
def action_rester(request, session_id):
    session = get_object_or_404(GameSession, pk=session_id)
    joueur = get_object_or_404(Player, game_session=session, user=request.user)
    try:
        GameEngine(session).rester(joueur)
    except ActionInterdite as exc:
        return JsonResponse({"ok": False, "erreur": str(exc)}, status=400)
    return JsonResponse({"ok": True, "redirect": True})

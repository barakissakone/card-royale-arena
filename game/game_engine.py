"""
Moteur de jeu du Blackjack (avec cartes Fou / Joker et systeme de mise).

Toute la logique metier (melange, distribution, calcul de score, machine a
etats des tours, Joker, mise, determination du gagnant) vit ici, hors des
vues Django, conformement au principe de responsabilite unique (SRP).

Les vues (views.py) ne font qu'appeler ces fonctions et traduire le resultat
en reponse HTTP/JSON.

Simplification assumee : un Fou distribue dans la main INITIALE (les 2
premieres cartes) est automatiquement fixe a 10 points, pour ne pas bloquer
la distribution simultanee de plusieurs joueurs. Le choix interactif (1 ou
10 points) n'intervient que lorsqu'un joueur TIRE un Fou en cours de manche
- c'est le moment ou la mise en scene "le joueur choisit sa valeur" a le
plus de sens.
"""

from dataclasses import dataclass

from django.db import transaction

from .models import Card, Deck, GameSession, MoveLog, Player, bonus_jetons_pour_skin


class ActionInterdite(Exception):
    """Levee quand une action ne respecte pas les regles ou l'etat de la partie."""


@dataclass
class ResultatManche:
    joueur_id: int
    score: int
    a_saute: bool
    resultat: str


XP_GAGNE = 50
XP_EGALITE = 20
XP_PERDU = 10

BONUS_GROUPE_PAR_JOUEUR = (
    25  # jetons offerts en plus, par joueur supplementaire a la table, en cas de victoire
)


def valeur_main(card_ids, choix_jokers=None):
    """Calcule le score d'une main en gerant l'As (11 ou 1) et le Fou (1 ou 10)."""
    choix_jokers = choix_jokers or {}
    cartes = {c.id: c for c in Card.objects.filter(id__in=card_ids)}
    total = 0
    nb_as = 0
    for cid in card_ids:
        carte = cartes[cid]
        if carte.est_joker:
            # 10 par defaut tant que le joueur n'a pas encore choisi (score provisoire affiche a l'ecran)
            total += choix_jokers.get(str(cid), 10)
        else:
            total += carte.value
            if carte.rank == "A":
                nb_as += 1
    while total > 21 and nb_as > 0:
        total -= 10  # un As compte pour 1 au lieu de 11
        nb_as -= 1
    return total


def joker_en_attente(joueur: Player):
    """Renvoie l'id du premier Fou de la main du joueur dont la valeur n'est pas
    encore choisie, ou None si aucun Fou n'est en attente."""
    for cid in joueur.main:
        if str(cid) in joueur.choix_jokers:
            continue
        if Card.objects.get(id=cid).est_joker:
            return cid
    return None


def recompense_pour_resultat(resultat, mise, bonus_jetons_pct=0, nb_joueurs=1):
    """Renvoie (delta_jetons, delta_xp) pour un resultat donne - utilise a la fois
    par le moteur (pour appliquer la recompense) et par les vues (pour animer
    l'ecran de victoire/defaite a partir des memes regles).

    bonus_jetons_pct est le bonus (en %) accorde par le dos de carte equipe
    (voir models.bonus_jetons_pour_skin) : c'est ce qui rend la boutique utile,
    au-dela du simple cosmetique.

    nb_joueurs est le nombre de joueurs presents a la table : jouer a plusieurs
    rapporte des jetons supplementaires en cas de victoire (BONUS_GROUPE_PAR_JOUEUR
    par joueur en plus de soi-meme) - c'est ce qui rend le jeu en groupe
    reellement avantageux par rapport au solo, pas juste "la meme partie a cote."""
    if resultat == Player.Resultat.GAGNE:
        delta_jetons = round(2 * mise * (1 + bonus_jetons_pct / 100))
        delta_jetons += max(0, nb_joueurs - 1) * BONUS_GROUPE_PAR_JOUEUR
        delta_xp = XP_GAGNE
    elif resultat == Player.Resultat.EGALITE:
        delta_jetons, delta_xp = mise, XP_EGALITE
    else:
        delta_jetons, delta_xp = 0, XP_PERDU
    return delta_jetons, delta_xp


class GameEngine:
    """Encapsule le cycle de vie complet d'une partie de Blackjack."""

    def __init__(self, session: GameSession):
        self.session = session

    # -- Mise en place ----------------------------------------------------
    @transaction.atomic
    def demarrer_partie(self):
        session = self.session
        if session.statut != GameSession.Statut.EN_ATTENTE:
            raise ActionInterdite("La partie a deja demarre.")
        joueurs = list(session.joueurs_actifs)
        if not joueurs:
            raise ActionInterdite("Impossible de demarrer sans joueur.")

        # verification et prelevement de la mise INDIVIDUELLE de chaque joueur avant de distribuer
        # (chaque joueur mise ce qu'il veut/peut, independamment des autres - voir Player.mise)
        for joueur in joueurs:
            profil = joueur.user.profile
            if profil.jetons < joueur.mise:
                raise ActionInterdite(
                    f"{joueur.user.username} n'a pas assez de jetons pour sa mise de {joueur.mise}."
                )
        for joueur in joueurs:
            profil = joueur.user.profile
            profil.jetons -= joueur.mise
            profil.save(update_fields=["jetons"])

        deck, _ = Deck.objects.get_or_create(game_session=session)
        deck.melanger()

        # distribution de deux cartes a chaque joueur puis au croupier
        for joueur in joueurs:
            main = [deck.piocher(), deck.piocher()]
            # un Fou distribue des le depart est fixe a 10 points (voir docstring du module)
            choix = {str(cid): 10 for cid in main if Card.objects.get(id=cid).est_joker}
            joueur.main = main
            joueur.choix_jokers = choix
            joueur.score = valeur_main(main, choix)
            joueur.save(update_fields=["main", "choix_jokers", "score"])
            MoveLog.objects.create(
                game_session=session,
                joueur=joueur,
                action=MoveLog.Action.DISTRIBUTION,
                detail=f"Main initiale: score {joueur.score}",
            )

        session.main_croupier = [deck.piocher(), deck.piocher()]
        session.croupier_score = valeur_main(session.main_croupier)
        session.tour_actuel = 0
        session.save(update_fields=["main_croupier", "croupier_score", "tour_actuel"])
        session.demarrer()
        MoveLog.objects.create(
            game_session=session,
            action=MoveLog.Action.DISTRIBUTION,
            detail="Le croupier recoit sa main initiale",
        )
        return session

    # -- Actions joueur -----------------------------------------------------
    @transaction.atomic
    def tirer(self, joueur: Player):
        self._verifier_tour(joueur)
        deck = self.session.deck
        carte_id = deck.piocher()
        joueur.main = [*joueur.main, carte_id]
        carte = Card.objects.get(id=carte_id)

        if carte.est_joker:
            # le tour reste en pause : le joueur doit d'abord choisir 1 ou 10 points
            joueur.score = valeur_main(joueur.main, joueur.choix_jokers)
            joueur.a_tire = True
            joueur.save(update_fields=["main", "score", "a_tire"])
            MoveLog.objects.create(
                game_session=self.session,
                joueur=joueur,
                action=MoveLog.Action.TIRE,
                carte_id=carte_id,
                detail="Le Fou ! Choisissez sa valeur (1 ou 10 points).",
            )
            return joueur

        joueur.score = valeur_main(joueur.main, joueur.choix_jokers)
        joueur.a_tire = True
        if joueur.score > 21:
            joueur.a_saute = True
        joueur.save(update_fields=["main", "score", "a_tire", "a_saute"])
        MoveLog.objects.create(
            game_session=self.session,
            joueur=joueur,
            action=MoveLog.Action.SAUTE if joueur.a_saute else MoveLog.Action.TIRE,
            carte_id=carte_id,
            detail=f"Score: {joueur.score}",
        )
        if joueur.a_saute:
            self._passer_au_suivant()
        return joueur

    @transaction.atomic
    def choisir_valeur_joker(self, joueur: Player, carte_id: int, valeur: int):
        """Resout la valeur (1 ou 10) du dernier Fou tire par le joueur."""
        if valeur not in (1, 10):
            raise ActionInterdite("La valeur du Fou doit etre 1 ou 10.")
        session = self.session
        if session.statut != GameSession.Statut.EN_COURS:
            raise ActionInterdite("La partie n'est pas en cours.")
        if session.joueur_courant is None or session.joueur_courant.pk != joueur.pk:
            raise ActionInterdite("Ce n'est pas votre tour.")
        if carte_id not in joueur.main:
            raise ActionInterdite("Cette carte n'est pas dans votre main.")
        if str(carte_id) in joueur.choix_jokers:
            raise ActionInterdite("La valeur de ce Fou a deja ete choisie.")

        joueur.choix_jokers = {**joueur.choix_jokers, str(carte_id): valeur}
        joueur.score = valeur_main(joueur.main, joueur.choix_jokers)
        if joueur.score > 21:
            joueur.a_saute = True
        joueur.save(update_fields=["choix_jokers", "score", "a_saute"])
        MoveLog.objects.create(
            game_session=session,
            joueur=joueur,
            action=MoveLog.Action.CHOIX_JOKER,
            carte_id=carte_id,
            detail=f"Fou fixe a {valeur} points - score {joueur.score}",
        )
        if joueur.a_saute:
            self._passer_au_suivant()
        return joueur

    @transaction.atomic
    def rester(self, joueur: Player):
        self._verifier_tour(joueur)
        joueur.reste = True
        joueur.save(update_fields=["reste"])
        MoveLog.objects.create(
            game_session=self.session,
            joueur=joueur,
            action=MoveLog.Action.RESTE,
            detail=f"Score final: {joueur.score}",
        )
        self._passer_au_suivant()
        return joueur

    def _verifier_tour(self, joueur: Player):
        session = self.session
        if session.statut != GameSession.Statut.EN_COURS:
            raise ActionInterdite("La partie n'est pas en cours.")
        if session.joueur_courant is None or session.joueur_courant.pk != joueur.pk:
            raise ActionInterdite("Ce n'est pas votre tour.")
        if not joueur.peut_jouer:
            raise ActionInterdite("Vous avez deja termine votre tour.")
        if joker_en_attente(joueur) is not None:
            raise ActionInterdite("Choisissez d'abord la valeur de votre Fou.")

    def _passer_au_suivant(self):
        session = self.session
        session.tour_actuel += 1
        session.save(update_fields=["tour_actuel"])
        joueurs = list(session.joueurs_actifs)
        if session.tour_actuel >= len(joueurs):
            self.jouer_tour_croupier()

    # -- Croupier & fin de partie --------------------------------------------
    @transaction.atomic
    def jouer_tour_croupier(self):
        session = self.session
        deck = session.deck
        joueurs = list(session.joueurs_actifs)
        # si tous les joueurs ont saute, le croupier ne tire pas
        if any(not j.a_saute for j in joueurs):
            while session.croupier_score < 17:
                carte_id = deck.piocher()
                session.main_croupier = [*session.main_croupier, carte_id]
                # le Fou du croupier vaut toujours 10 (pas de choix interactif pour lui)
                session.croupier_score = valeur_main(session.main_croupier)
                MoveLog.objects.create(
                    game_session=session,
                    action=MoveLog.Action.CROUPIER_TIRE,
                    carte_id=carte_id,
                    detail=f"Score croupier: {session.croupier_score}",
                )
        session.croupier_saute = session.croupier_score > 21
        session.save(update_fields=["main_croupier", "croupier_score", "croupier_saute"])
        self._determiner_gagnants(joueurs)
        session.terminer()
        MoveLog.objects.create(
            game_session=session,
            action=MoveLog.Action.FIN_PARTIE,
            detail=f"Croupier: {session.croupier_score}" + (" (saute)" if session.croupier_saute else ""),
        )
        return session

    def _determiner_gagnants(self, joueurs):
        session = self.session
        nb_joueurs = len(joueurs)
        for joueur in joueurs:
            if joueur.a_saute:
                joueur.resultat = Player.Resultat.PERDU
            elif session.croupier_saute or joueur.score > session.croupier_score:
                joueur.resultat = Player.Resultat.GAGNE
            elif joueur.score == session.croupier_score:
                joueur.resultat = Player.Resultat.EGALITE
            else:
                joueur.resultat = Player.Resultat.PERDU
            joueur.save(update_fields=["resultat"])
            self._mettre_a_jour_profil(joueur, nb_joueurs)

    def _mettre_a_jour_profil(self, joueur: Player, nb_joueurs: int = 1):
        """Regle la mise et l'XP : le prelevement de la mise a deja eu lieu au demarrage."""
        profil = joueur.user.profile
        bonus_jetons_pct = bonus_jetons_pour_skin(profil.skin_actif)
        delta_jetons, delta_xp = recompense_pour_resultat(
            joueur.resultat, joueur.mise, bonus_jetons_pct, nb_joueurs
        )
        profil.parties_jouees += 1
        if joueur.resultat == Player.Resultat.GAGNE:
            profil.victoires += 1
        elif joueur.resultat == Player.Resultat.PERDU:
            profil.defaites += 1
        else:
            profil.egalites += 1
        profil.jetons += delta_jetons
        profil.xp += delta_xp
        profil.save(update_fields=["parties_jouees", "victoires", "defaites", "egalites", "jetons", "xp"])

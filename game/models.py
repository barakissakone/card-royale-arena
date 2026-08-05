"""
Modelisation ORM du jeu de Blackjack (Vingt-et-un simplifie).

Card        -> les 52 cartes de reference (creees une fois, en donnees fixes)
Deck        -> le paquet vivant d'une partie donnee (ordre restant, pioche, melange)
GameSession -> l'etat d'une partie (statut, tour courant, main du croupier)
Player      -> un joueur inscrit a une partie (main, score, statut)
MoveLog     -> historique trace de chaque coup joue
"""

from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone


class Suit(models.TextChoices):
    COEUR = "C", "Coeur"
    CARREAU = "D", "Carreau"
    PIQUE = "P", "Pique"
    TREFLE = "T", "Trefle"
    JOKER_ROUGE = "JR", "Joker rouge"
    JOKER_NOIR = "JN", "Joker noir"


class Rank(models.TextChoices):
    DEUX = "2", "2"
    TROIS = "3", "3"
    QUATRE = "4", "4"
    CINQ = "5", "5"
    SIX = "6", "6"
    SEPT = "7", "7"
    HUIT = "8", "8"
    NEUF = "9", "9"
    DIX = "10", "10"
    VALET = "J", "Valet"
    DAME = "Q", "Dame"
    ROI = "K", "Roi"
    AS = "A", "As"
    FOU = "F", "Fou"

    @property
    def blackjack_value(self):
        if self.value == "F":
            return None  # le Fou n'a pas de valeur fixe : le joueur choisit 1 ou 10
        if self.value == "A":
            return 11
        if self.value in ("J", "Q", "K"):
            return 10
        return int(self.value)


SKINS_BOUTIQUE = [
    {"id": "feutre", "nom": "Feutre Royal", "rarete": "commun", "prix": 0, "bonus_jetons": 0},
    {"id": "saphir", "nom": "Saphir Nocturne", "rarete": "rare", "prix": 300, "bonus_jetons": 5},
    {"id": "ambre", "nom": "Ambre Imperial", "rarete": "epique", "prix": 800, "bonus_jetons": 10},
    {"id": "prisme", "nom": "Prisme Legendaire", "rarete": "legendaire", "prix": 2000, "bonus_jetons": 15},
]


def bonus_jetons_pour_skin(skin_id):
    """Bonus de jetons (en %) accorde sur les gains, par le dos de carte actuellement equipe."""
    skin = next((s for s in SKINS_BOUTIQUE if s["id"] == skin_id), None)
    return skin["bonus_jetons"] if skin else 0


class Profile(models.Model):
    """Statistiques persistantes d'un joueur, liees a son compte Django."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    pseudo = models.CharField(max_length=30, blank=True)
    parties_jouees = models.PositiveIntegerField(default=0)
    victoires = models.PositiveIntegerField(default=0)
    defaites = models.PositiveIntegerField(default=0)
    egalites = models.PositiveIntegerField(default=0)
    jetons = models.PositiveIntegerField(default=500)
    xp = models.PositiveIntegerField(default=0)
    a_vu_tutoriel = models.BooleanField(default=False)
    skin_actif = models.CharField(max_length=20, default="feutre")
    skins_debloques = models.JSONField(default=list, blank=True)
    dernier_bonus = models.DateTimeField(null=True, blank=True)

    BONUS_QUOTIDIEN_JETONS = 150
    BONUS_QUOTIDIEN_DELAI_HEURES = 1
    BONUS_QUOTIDIEN_SEUIL_JETONS = 50  # reclamable seulement si on n'a plus assez pour la mise minimum
    TAUX_CONVERSION_FICTIF = 0.01  # euros "fictifs" par jeton - purement decoratif, aucun argent reel

    class Meta:
        verbose_name = "Profil"
        verbose_name_plural = "Profils"

    def __str__(self):
        return f"Profil de {self.user.username}"

    @property
    def nom_affiche(self):
        """Le pseudo choisi par le joueur, sinon son identifiant de compte."""
        return self.pseudo.strip() if self.pseudo.strip() else self.user.username

    @property
    def taux_victoire(self):
        if self.parties_jouees == 0:
            return 0
        return round(100 * self.victoires / self.parties_jouees, 1)

    @property
    def valeur_fictive_euros(self):
        """Conversion purement decorative des jetons en euros "fictifs", pour
        rendre l'economie du jeu plus concrete. AUCUN argent reel n'est implique
        nulle part : rien n'est achetable, retirable ni echangeable contre de
        la vraie monnaie."""
        return round(self.jetons * self.TAUX_CONVERSION_FICTIF, 2)

    @property
    def bonus_disponible(self):
        """True si le bonus peut etre reclame : il ne se debloque QUE si le joueur
        n'a plus assez de jetons pour miser (evite un revenu passif illimite)."""
        if self.jetons >= self.BONUS_QUOTIDIEN_SEUIL_JETONS:
            return False
        if self.dernier_bonus is None:
            return True
        return timezone.now() >= self.dernier_bonus + timedelta(hours=self.BONUS_QUOTIDIEN_DELAI_HEURES)

    @property
    def prochain_bonus_le(self):
        """Date/heure du prochain bonus, uniquement pertinent si l'on est sous le
        seuil mais encore en cooldown. None sinon (bonus disponible, ou jetons suffisants)."""
        if self.bonus_disponible or self.jetons >= self.BONUS_QUOTIDIEN_SEUIL_JETONS:
            return None
        return self.dernier_bonus + timedelta(hours=self.BONUS_QUOTIDIEN_DELAI_HEURES)

    def reclamer_bonus(self):
        """Attribue le bonus quotidien si disponible. Renvoie True si reclame, False sinon.

        Existe pour resoudre un vrai probleme : un joueur qui tombe a court de jetons
        n'avait auparavant aucun moyen d'en regagner (il faut deja miser pour jouer)."""
        if not self.bonus_disponible:
            return False
        self.jetons += self.BONUS_QUOTIDIEN_JETONS
        self.dernier_bonus = timezone.now()
        self.save(update_fields=["jetons", "dernier_bonus"])
        return True

    @property
    def niveau(self):
        """100 XP par niveau. Niveau 1 a 0 XP."""
        return self.xp // 100 + 1

    @property
    def titre_niveau(self):
        """Titre de rang affiche a cote du niveau, purement cosmetique."""
        niveau = self.niveau
        if niveau >= 10:
            return "Legende de la table"
        if niveau >= 6:
            return "Expert"
        if niveau >= 3:
            return "Joueur confirme"
        return "Novice"

    @property
    def xp_dans_niveau(self):
        return self.xp % 100

    def possede_skin(self, skin_id):
        return skin_id == "feutre" or skin_id in self.skins_debloques


class Card(models.Model):
    """Les 52 cartes standard + 2 Jokers (cartes speciales). Table de reference, creee une seule fois."""

    SYMBOLES = {
        "C": "\u2665",
        "D": "\u2666",
        "P": "\u2660",
        "T": "\u2663",
        "JR": "\U0001f0cf",
        "JN": "\U0001f0cf",
    }

    suit = models.CharField(max_length=2, choices=Suit.choices)
    rank = models.CharField(max_length=2, choices=Rank.choices)

    class Meta:
        unique_together = ("suit", "rank")
        ordering = ["suit", "rank"]
        verbose_name = "Carte"
        verbose_name_plural = "Cartes"

    def __str__(self):
        return f"{self.get_rank_display()} de {self.get_suit_display()}"

    @property
    def est_joker(self):
        return self.rank == Rank.FOU

    @property
    def value(self):
        """None pour un Joker : sa valeur est choisie par le joueur (voir Player.choix_jokers)."""
        return Rank(self.rank).blackjack_value

    @property
    def symbole(self):
        return self.SYMBOLES[self.suit]

    @property
    def code(self):
        """Code court utilise cote client, ex: 'AS-C', '10-P'."""
        return f"{self.rank}-{self.suit}"

    @staticmethod
    def seed_standard_deck():
        """Cree les 52 cartes standard + les 2 Jokers en base si elles n'existent pas encore."""
        created = 0
        for suit in (Suit.COEUR, Suit.CARREAU, Suit.PIQUE, Suit.TREFLE):
            for rank in Rank:
                if rank == Rank.FOU:
                    continue
                _, was_created = Card.objects.get_or_create(suit=suit, rank=rank)
                created += int(was_created)
        for suit in (Suit.JOKER_ROUGE, Suit.JOKER_NOIR):
            _, was_created = Card.objects.get_or_create(suit=suit, rank=Rank.FOU)
            created += int(was_created)
        return created


class GameSession(models.Model):
    class Statut(models.TextChoices):
        EN_ATTENTE = "EN_ATTENTE", "En attente"
        EN_COURS = "EN_COURS", "En cours"
        TERMINEE = "TERMINEE", "Terminee"

    statut = models.CharField(max_length=12, choices=Statut.choices, default=Statut.EN_ATTENTE)
    hote = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="parties_hote")
    code = models.CharField(max_length=16, unique=True, editable=False, default="")
    mise = models.PositiveIntegerField(default=100)
    tour_actuel = models.PositiveIntegerField(default=0)
    main_croupier = models.JSONField(default=list, blank=True)
    croupier_score = models.PositiveIntegerField(default=0)
    croupier_saute = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Partie"
        verbose_name_plural = "Parties"

    def __str__(self):
        return f"Partie #{self.pk} ({self.get_statut_display()})"

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = self._generer_code_unique()
        super().save(*args, **kwargs)

    @staticmethod
    def _generer_code_unique():
        import random
        import string

        while True:
            code = "ROYAL-" + "".join(random.choices(string.digits, k=5))
            if not GameSession.objects.filter(code=code).exists():
                return code

    def demarrer(self):
        self.statut = self.Statut.EN_COURS
        self.started_at = timezone.now()
        self.save(update_fields=["statut", "started_at"])

    def terminer(self):
        self.statut = self.Statut.TERMINEE
        self.ended_at = timezone.now()
        self.save(update_fields=["statut", "ended_at"])

    @property
    def joueurs_actifs(self):
        return self.joueurs.filter(a_quitte=False).order_by("position")

    @property
    def joueur_courant(self):
        joueurs = list(self.joueurs_actifs)
        if not joueurs or self.tour_actuel >= len(joueurs):
            return None
        return joueurs[self.tour_actuel]


class Deck(models.Model):
    """Le paquet vivant d'une partie: ordre des cartes restantes a piocher."""

    game_session = models.OneToOneField(GameSession, on_delete=models.CASCADE, related_name="deck")
    cartes_restantes = models.JSONField(default=list)  # liste d'ids Card, dans l'ordre de pioche
    cartes_defaussees = models.JSONField(default=list)

    class Meta:
        verbose_name = "Paquet"
        verbose_name_plural = "Paquets"

    def __str__(self):
        return f"Paquet de la partie #{self.game_session_id} ({len(self.cartes_restantes)} cartes)"

    def melanger(self):
        """Recompose et melange un paquet complet de 52 cartes."""
        import random

        ids = list(Card.objects.values_list("id", flat=True))
        random.shuffle(ids)
        self.cartes_restantes = ids
        self.cartes_defaussees = []
        self.save(update_fields=["cartes_restantes", "cartes_defaussees"])
        return self

    def piocher(self):
        """Retire et retourne l'id de la carte du dessus. Reforme le paquet si epuise."""
        if not self.cartes_restantes:
            if not self.cartes_defaussees:
                self.melanger()
            else:
                import random

                random.shuffle(self.cartes_defaussees)
                self.cartes_restantes = self.cartes_defaussees
                self.cartes_defaussees = []
        carte_id = self.cartes_restantes.pop(0)
        self.save(update_fields=["cartes_restantes"])
        return carte_id


class Player(models.Model):
    class Resultat(models.TextChoices):
        EN_COURS = "EN_COURS", "En cours"
        GAGNE = "GAGNE", "Gagne"
        PERDU = "PERDU", "Perdu"
        EGALITE = "EGALITE", "Egalite"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="participations"
    )
    game_session = models.ForeignKey(GameSession, on_delete=models.CASCADE, related_name="joueurs")
    position = models.PositiveIntegerField(default=0)
    mise = models.PositiveIntegerField(default=100)  # mise personnelle de CE joueur, independante des autres
    main = models.JSONField(default=list, blank=True)  # liste d'ids Card
    choix_jokers = models.JSONField(default=dict, blank=True)  # {"<card_id>": 1 ou 10}
    score = models.PositiveIntegerField(default=0)
    a_tire = models.BooleanField(default=False)
    a_saute = models.BooleanField(default=False)
    reste = models.BooleanField(default=False)
    a_quitte = models.BooleanField(default=False)
    resultat = models.CharField(max_length=10, choices=Resultat.choices, default=Resultat.EN_COURS)

    class Meta:
        unique_together = ("user", "game_session")
        ordering = ["position"]
        verbose_name = "Joueur de partie"
        verbose_name_plural = "Joueurs de partie"

    def __str__(self):
        return f"{self.user.username} @ Partie #{self.game_session_id}"

    @property
    def peut_jouer(self):
        return not (self.a_saute or self.reste or self.a_quitte)


class MoveLog(models.Model):
    class Action(models.TextChoices):
        DISTRIBUTION = "DISTRIBUTION", "Distribution"
        TIRE = "TIRE", "Tire une carte"
        CHOIX_JOKER = "CHOIX_JOKER", "Choisit la valeur du Fou"
        RESTE = "RESTE", "Reste"
        SAUTE = "SAUTE", "A saute (bust)"
        CROUPIER_TIRE = "CROUPIER_TIRE", "Le croupier tire"
        FIN_PARTIE = "FIN_PARTIE", "Fin de partie"

    game_session = models.ForeignKey(GameSession, on_delete=models.CASCADE, related_name="historique")
    joueur = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="coups", null=True, blank=True)
    action = models.CharField(max_length=20, choices=Action.choices)
    carte = models.ForeignKey(Card, on_delete=models.SET_NULL, null=True, blank=True)
    detail = models.CharField(max_length=140, blank=True)
    horodatage = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["horodatage"]
        verbose_name = "Entree du journal"
        verbose_name_plural = "Journal des coups"

    def __str__(self):
        acteur = self.joueur.user.username if self.joueur else "Croupier"
        return f"[{self.horodatage:%H:%M:%S}] {acteur}: {self.get_action_display()}"

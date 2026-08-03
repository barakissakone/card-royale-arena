from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .game_engine import ActionInterdite, GameEngine, joker_en_attente, valeur_main
from .models import Card, Deck, GameSession, Player

User = get_user_model()


class CardDeckTests(TestCase):
    """Tests unitaires sur la distribution des cartes et le melange (52 + 2 Jokers)."""

    def setUp(self):
        Card.seed_standard_deck()
        self.user = User.objects.create_user("alice", password="motdepasse123")
        self.session = GameSession.objects.create(hote=self.user)

    def test_seed_cree_54_cartes(self):
        self.assertEqual(Card.objects.count(), 54)

    def test_seed_cree_deux_jokers(self):
        self.assertEqual(Card.objects.filter(rank="F").count(), 2)

    def test_seed_est_idempotent(self):
        Card.seed_standard_deck()
        Card.seed_standard_deck()
        self.assertEqual(Card.objects.count(), 54)

    def test_melanger_remplit_54_cartes_distinctes(self):
        deck = Deck.objects.create(game_session=self.session)
        deck.melanger()
        self.assertEqual(len(deck.cartes_restantes), 54)
        self.assertEqual(len(set(deck.cartes_restantes)), 54)

    def test_piocher_retire_une_carte_du_paquet(self):
        deck = Deck.objects.create(game_session=self.session)
        deck.melanger()
        taille_avant = len(deck.cartes_restantes)
        carte_id = deck.piocher()
        self.assertIsInstance(carte_id, int)
        self.assertEqual(len(deck.cartes_restantes), taille_avant - 1)

    def test_piocher_recompose_le_paquet_quand_vide(self):
        deck = Deck.objects.create(game_session=self.session)
        deck.melanger()
        deck.cartes_restantes = []
        deck.cartes_defaussees = [c.id for c in Card.objects.all()]
        deck.save()
        carte_id = deck.piocher()
        self.assertIsInstance(carte_id, int)


class ScoringTests(TestCase):
    """Tests unitaires sur le comptage des points (valeur des mains), y compris le Fou."""

    def setUp(self):
        Card.seed_standard_deck()

    def _id(self, rank, suit="C"):
        return Card.objects.get(rank=rank, suit=suit).id

    def test_main_simple(self):
        main = [self._id("10"), self._id("7")]
        self.assertEqual(valeur_main(main), 17)

    def test_as_compte_11_si_possible(self):
        main = [self._id("A"), self._id("9")]
        self.assertEqual(valeur_main(main), 20)

    def test_as_retombe_a_1_pour_eviter_le_bust(self):
        main = [self._id("A"), self._id("9"), self._id("5")]
        self.assertEqual(valeur_main(main), 15)

    def test_deux_as_un_seul_compte_11(self):
        main = [self._id("A"), self._id("A"), self._id("9")]
        self.assertEqual(valeur_main(main), 21)

    def test_bust_au_dela_de_21(self):
        main = [self._id("K"), self._id("Q"), self._id("5")]
        self.assertEqual(valeur_main(main), 25)

    def test_fou_vaut_10_par_defaut_si_pas_encore_choisi(self):
        fou_id = self._id("F", suit="JR")
        main = [self._id("7"), fou_id]
        self.assertEqual(valeur_main(main), 17)

    def test_fou_prend_la_valeur_choisie(self):
        fou_id = self._id("F", suit="JR")
        main = [self._id("7"), fou_id]
        self.assertEqual(valeur_main(main, {str(fou_id): 1}), 8)
        self.assertEqual(valeur_main(main, {str(fou_id): 10}), 17)


class GameStateMachineTests(TestCase):
    """Tests d'integration sur les transitions d'etat de la partie."""

    def setUp(self):
        Card.seed_standard_deck()
        self.hote = User.objects.create_user("hote", password="motdepasse123")
        self.invite = User.objects.create_user("invite", password="motdepasse123")
        self.session = GameSession.objects.create(hote=self.hote)
        Player.objects.create(user=self.hote, game_session=self.session, position=0)
        Player.objects.create(user=self.invite, game_session=self.session, position=1)

    def test_partie_demarre_en_attente(self):
        self.assertEqual(self.session.statut, GameSession.Statut.EN_ATTENTE)

    def test_code_invitation_genere_automatiquement(self):
        self.assertTrue(self.session.code.startswith("ROYAL-"))

    def test_deux_parties_ont_des_codes_differents(self):
        autre = GameSession.objects.create(hote=self.hote)
        self.assertNotEqual(self.session.code, autre.code)

    def test_demarrer_distribue_les_mains_et_passe_en_cours(self):
        GameEngine(self.session).demarrer_partie()
        self.session.refresh_from_db()
        self.assertEqual(self.session.statut, GameSession.Statut.EN_COURS)
        for joueur in self.session.joueurs_actifs:
            self.assertEqual(len(joueur.main), 2)
        self.assertEqual(len(self.session.main_croupier), 2)

    def test_impossible_de_redemarrer_une_partie_en_cours(self):
        GameEngine(self.session).demarrer_partie()
        with self.assertRaises(ActionInterdite):
            GameEngine(self.session).demarrer_partie()

    def test_joueur_hors_tour_ne_peut_pas_jouer(self):
        GameEngine(self.session).demarrer_partie()
        self.session.refresh_from_db()
        joueur_hors_tour = self.session.joueurs.get(user=self.invite)
        with self.assertRaises(ActionInterdite):
            GameEngine(self.session).tirer(joueur_hors_tour)

    def test_rester_fait_passer_la_main_au_joueur_suivant(self):
        GameEngine(self.session).demarrer_partie()
        self.session.refresh_from_db()
        premier = self.session.joueur_courant
        GameEngine(self.session).rester(premier)
        self.session.refresh_from_db()
        self.assertEqual(self.session.tour_actuel, 1)

    def test_partie_se_termine_une_fois_tous_les_joueurs_passes(self):
        GameEngine(self.session).demarrer_partie()
        self.session.refresh_from_db()
        for _ in range(self.session.joueurs.count()):
            GameEngine(self.session).rester(self.session.joueur_courant)
            self.session.refresh_from_db()
        self.assertEqual(self.session.statut, GameSession.Statut.TERMINEE)
        for joueur in self.session.joueurs_actifs:
            self.assertIn(joueur.resultat, ["GAGNE", "PERDU", "EGALITE"])


class JokerTests(TestCase):
    """Tests d'integration sur le tirage et le choix de valeur du Fou."""

    def setUp(self):
        Card.seed_standard_deck()
        self.hote = User.objects.create_user("hote", password="motdepasse123")
        self.session = GameSession.objects.create(hote=self.hote)
        self.joueur = Player.objects.create(user=self.hote, game_session=self.session, position=0)
        GameEngine(self.session).demarrer_partie()
        self.session.refresh_from_db()
        self.joueur.refresh_from_db()

    def _forcer_tirage_du_fou(self):
        """Place manuellement un Fou en tete du paquet pour rendre le test deterministe."""
        fou = Card.objects.filter(rank="F").first()
        deck = self.session.deck
        deck.cartes_restantes = [fou.id, *deck.cartes_restantes]
        deck.save(update_fields=["cartes_restantes"])
        return fou

    def test_tirer_un_fou_met_le_tour_en_attente(self):
        fou = self._forcer_tirage_du_fou()
        GameEngine(self.session).tirer(self.joueur)
        self.joueur.refresh_from_db()
        self.assertEqual(joker_en_attente(self.joueur), fou.id)

    def test_impossible_de_continuer_sans_choisir_la_valeur_du_fou(self):
        self._forcer_tirage_du_fou()
        GameEngine(self.session).tirer(self.joueur)
        self.joueur.refresh_from_db()
        with self.assertRaises(ActionInterdite):
            GameEngine(self.session).rester(self.joueur)

    def test_choisir_la_valeur_du_fou_met_a_jour_le_score(self):
        fou = self._forcer_tirage_du_fou()
        GameEngine(self.session).tirer(self.joueur)
        self.joueur.refresh_from_db()
        score_avant_choix = self.joueur.score  # provisoire (Fou = 10 par defaut)
        GameEngine(self.session).choisir_valeur_joker(self.joueur, fou.id, 1)
        self.joueur.refresh_from_db()
        self.assertEqual(self.joueur.score, score_avant_choix - 9)
        self.assertIsNone(joker_en_attente(self.joueur))

    def test_valeur_de_fou_invalide_est_refusee(self):
        fou = self._forcer_tirage_du_fou()
        GameEngine(self.session).tirer(self.joueur)
        self.joueur.refresh_from_db()
        with self.assertRaises(ActionInterdite):
            GameEngine(self.session).choisir_valeur_joker(self.joueur, fou.id, 7)


class MiseTests(TestCase):
    """Tests d'integration sur le prelevement et le versement des jetons mises."""

    def setUp(self):
        Card.seed_standard_deck()
        self.hote = User.objects.create_user("hote", password="motdepasse123")

    def test_la_mise_est_prelevee_au_demarrage(self):
        session = GameSession.objects.create(hote=self.hote, mise=100)
        Player.objects.create(user=self.hote, game_session=session, position=0)
        jetons_avant = self.hote.profile.jetons
        GameEngine(session).demarrer_partie()
        self.hote.profile.refresh_from_db()
        self.assertEqual(self.hote.profile.jetons, jetons_avant - 100)

    def test_jetons_insuffisants_empeche_le_demarrage(self):
        self.hote.profile.jetons = 10
        self.hote.profile.save(update_fields=["jetons"])
        session = GameSession.objects.create(hote=self.hote, mise=100)
        Player.objects.create(user=self.hote, game_session=session, position=0)
        with self.assertRaises(ActionInterdite):
            GameEngine(session).demarrer_partie()
        self.hote.profile.refresh_from_db()
        self.assertEqual(self.hote.profile.jetons, 10)  # rien preleve si echec

    def test_victoire_rapporte_le_double_de_la_mise(self):
        session = GameSession.objects.create(hote=self.hote, mise=100)
        joueur = Player.objects.create(user=self.hote, game_session=session, position=0)
        engine = GameEngine(session)
        jetons_avant_prelevement = self.hote.profile.jetons
        engine.demarrer_partie()
        session.refresh_from_db()
        self.hote.profile.refresh_from_db()
        jetons_apres_prelevement = self.hote.profile.jetons
        self.assertEqual(jetons_apres_prelevement, jetons_avant_prelevement - 100)
        # on force une victoire nette en fixant les scores directement
        joueur.refresh_from_db()
        joueur.score = 20
        joueur.save(update_fields=["score"])
        session.croupier_score = 15
        session.save(update_fields=["croupier_score"])
        engine._determiner_gagnants([joueur])
        self.hote.profile.refresh_from_db()
        self.assertEqual(self.hote.profile.jetons, jetons_apres_prelevement + 200)


class ExperienceEtNiveauTests(TestCase):
    """Tests unitaires sur le calcul du niveau a partir de l'XP."""

    def setUp(self):
        Card.seed_standard_deck()
        self.user = User.objects.create_user("xp_user", password="motdepasse123")

    def test_niveau_1_par_defaut(self):
        self.assertEqual(self.user.profile.niveau, 1)

    def test_niveau_2_a_100_xp(self):
        self.user.profile.xp = 100
        self.user.profile.save(update_fields=["xp"])
        self.assertEqual(self.user.profile.niveau, 2)

    def test_xp_dans_niveau(self):
        self.user.profile.xp = 150
        self.user.profile.save(update_fields=["xp"])
        self.assertEqual(self.user.profile.xp_dans_niveau, 50)

    def test_victoire_rapporte_de_lxp(self):
        session = GameSession.objects.create(hote=self.user, mise=100)
        joueur = Player.objects.create(user=self.user, game_session=session, position=0)
        engine = GameEngine(session)
        engine.demarrer_partie()
        joueur.refresh_from_db()
        joueur.score = 20
        joueur.save(update_fields=["score"])
        session.croupier_score = 15
        session.save(update_fields=["croupier_score"])
        engine._determiner_gagnants([joueur])
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.xp, 50)


class BoutiqueTests(TestCase):
    """Tests d'integration sur l'achat et la selection de skins de cartes."""

    def setUp(self):
        Card.seed_standard_deck()
        self.user = User.objects.create_user("acheteur", password="motdepasse123")
        self.client.login(username="acheteur", password="motdepasse123")

    def test_skin_par_defaut_deja_possede(self):
        self.assertTrue(self.user.profile.possede_skin("feutre"))

    def test_boutique_accessible(self):
        reponse = self.client.get(reverse("game:boutique"))
        self.assertEqual(reponse.status_code, 200)

    def test_achat_reussi_deduit_les_jetons(self):
        self.user.profile.jetons = 500
        self.user.profile.save(update_fields=["jetons"])
        reponse = self.client.post(reverse("game:boutique_acheter", args=["saphir"]))
        self.assertRedirects(reponse, reverse("game:boutique"))
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.jetons, 200)
        self.assertIn("saphir", self.user.profile.skins_debloques)

    def test_achat_refuse_si_jetons_insuffisants(self):
        self.user.profile.jetons = 10
        self.user.profile.save(update_fields=["jetons"])
        self.client.post(reverse("game:boutique_acheter", args=["saphir"]))
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.jetons, 10)
        self.assertNotIn("saphir", self.user.profile.skins_debloques)

    def test_impossible_dequiper_un_skin_non_possede(self):
        reponse = self.client.post(reverse("game:boutique_choisir", args=["prisme"]))
        self.assertRedirects(reponse, reverse("game:boutique"))
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.skin_actif, "feutre")

    def test_equiper_un_skin_possede(self):
        self.user.profile.jetons = 500
        self.user.profile.skins_debloques = ["saphir"]
        self.user.profile.save(update_fields=["jetons", "skins_debloques"])
        self.client.post(reverse("game:boutique_choisir", args=["saphir"]))
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.skin_actif, "saphir")


class PseudoTests(TestCase):
    """Tests sur le pseudo de joueur (nom affiche distinct de l'identifiant de compte)."""

    def setUp(self):
        Card.seed_standard_deck()

    def test_nom_affiche_utilise_le_username_par_defaut(self):
        u = User.objects.create_user("compteperso", password="motdepasse123")
        self.assertEqual(u.profile.nom_affiche, "compteperso")

    def test_nom_affiche_utilise_le_pseudo_si_defini(self):
        u = User.objects.create_user("compteperso", password="motdepasse123")
        u.profile.pseudo = "Le Requin"
        u.profile.save(update_fields=["pseudo"])
        self.assertEqual(u.profile.nom_affiche, "Le Requin")

    def test_inscription_avec_pseudo_lenregistre(self):
        reponse = self.client.post(
            reverse("game:inscription"),
            {
                "username": "nouveaujoueur",
                "password1": "motdepasse-complexe-123",
                "password2": "motdepasse-complexe-123",
                "pseudo": "Reine du Poker",
            },
        )
        user = User.objects.get(username="nouveaujoueur")
        self.assertEqual(reponse.status_code, 302)
        self.assertEqual(user.profile.pseudo, "Reine du Poker")

    def test_modifier_pseudo_depuis_le_salon(self):
        u = User.objects.create_user("modifieur", password="motdepasse123")
        self.client.login(username="modifieur", password="motdepasse123")
        self.client.post(reverse("game:modifier_pseudo"), {"pseudo": "Nouveau Nom"})
        u.profile.refresh_from_db()
        self.assertEqual(u.profile.pseudo, "Nouveau Nom")


class BonusBoutiqueTests(TestCase):
    """Tests sur le bonus d'XP accorde par les dos de cartes de la boutique."""

    def setUp(self):
        Card.seed_standard_deck()
        self.hote = User.objects.create_user("bonusjoueur", password="motdepasse123")

    def test_aucun_bonus_avec_le_dos_par_defaut(self):
        session = GameSession.objects.create(hote=self.hote, mise=100)
        joueur = Player.objects.create(user=self.hote, game_session=session, position=0)
        engine = GameEngine(session)
        engine.demarrer_partie()
        joueur.refresh_from_db()
        joueur.score = 20
        joueur.save(update_fields=["score"])
        session.croupier_score = 15
        session.save(update_fields=["croupier_score"])
        engine._determiner_gagnants([joueur])
        self.hote.profile.refresh_from_db()
        self.assertEqual(self.hote.profile.xp, 50)  # XP_GAGNE sans bonus

    def test_bonus_legendaire_augmente_lxp_gagnee(self):
        self.hote.profile.jetons = 3000
        self.hote.profile.skins_debloques = ["prisme"]
        self.hote.profile.skin_actif = "prisme"
        self.hote.profile.save(update_fields=["jetons", "skins_debloques", "skin_actif"])
        session = GameSession.objects.create(hote=self.hote, mise=100)
        joueur = Player.objects.create(user=self.hote, game_session=session, position=0)
        engine = GameEngine(session)
        engine.demarrer_partie()
        joueur.refresh_from_db()
        joueur.score = 20
        joueur.save(update_fields=["score"])
        session.croupier_score = 15
        session.save(update_fields=["croupier_score"])
        engine._determiner_gagnants([joueur])
        self.hote.profile.refresh_from_db()
        self.assertEqual(self.hote.profile.xp, 68)  # 50 * 1.35 = 67.5 arrondi a 68


class TitreNiveauTests(TestCase):
    """Tests sur le titre de rang cosmetique associe au niveau."""

    def setUp(self):
        Card.seed_standard_deck()
        self.user = User.objects.create_user("rangjoueur", password="motdepasse123")

    def test_titre_novice_par_defaut(self):
        self.assertEqual(self.user.profile.titre_niveau, "Novice")

    def test_titre_joueur_confirme_a_partir_du_niveau_3(self):
        self.user.profile.xp = 250  # niveau 3
        self.user.profile.save(update_fields=["xp"])
        self.assertEqual(self.user.profile.titre_niveau, "Joueur confirme")

    def test_titre_legende_a_partir_du_niveau_10(self):
        self.user.profile.xp = 950  # niveau 10
        self.user.profile.save(update_fields=["xp"])
        self.assertEqual(self.user.profile.titre_niveau, "Legende de la table")


class RejoindrePartieDemarreeTests(TestCase):
    """Tests sur le blocage de l'acces a une partie deja commencee/terminee."""

    def setUp(self):
        Card.seed_standard_deck()
        self.hote = User.objects.create_user("hotebloque", password="motdepasse123")
        self.tiers = User.objects.create_user("tiersbloque", password="motdepasse123")

    def test_impossible_de_rejoindre_par_code_une_partie_en_cours(self):
        session = GameSession.objects.create(hote=self.hote, mise=100)
        Player.objects.create(user=self.hote, game_session=session, position=0)
        GameEngine(session).demarrer_partie()
        self.client.login(username="tiersbloque", password="motdepasse123")
        reponse = self.client.post(reverse("game:rejoindre_par_code"), {"code": session.code})
        self.assertRedirects(reponse, reverse("game:accueil"))
        self.assertFalse(session.joueurs.filter(user=self.tiers).exists())

    def test_un_joueur_deja_inscrit_peut_revenir_sur_sa_partie_en_cours(self):
        session = GameSession.objects.create(hote=self.hote, mise=100)
        Player.objects.create(user=self.hote, game_session=session, position=0)
        Player.objects.create(user=self.tiers, game_session=session, position=1)
        GameEngine(session).demarrer_partie()
        self.client.login(username="tiersbloque", password="motdepasse123")
        reponse = self.client.post(reverse("game:rejoindre_par_code"), {"code": session.code})
        self.assertRedirects(reponse, reverse("game:table", args=[session.pk]))

    def test_bouton_rejoindre_liste_donne_message_clair_si_partie_demarree(self):
        session = GameSession.objects.create(hote=self.hote, mise=100)
        Player.objects.create(user=self.hote, game_session=session, position=0)
        GameEngine(session).demarrer_partie()
        self.client.login(username="tiersbloque", password="motdepasse123")
        reponse = self.client.post(reverse("game:rejoindre_partie", args=[session.pk]))
        self.assertRedirects(reponse, reverse("game:accueil"))
        self.assertFalse(session.joueurs.filter(user=self.tiers).exists())


class ViewsAndPermissionsTests(TestCase):
    """Tests d'integration sur les vues Django et les permissions d'acces."""

    def setUp(self):
        Card.seed_standard_deck()
        self.user = User.objects.create_user("bob", password="motdepasse123")
        self.autre = User.objects.create_user("marie", password="motdepasse123")

    def test_accueil_redirige_si_non_connecte(self):
        reponse = self.client.get(reverse("game:accueil"))
        self.assertEqual(reponse.status_code, 302)

    def test_accueil_accessible_si_connecte(self):
        self.client.login(username="bob", password="motdepasse123")
        reponse = self.client.get(reverse("game:accueil"))
        self.assertEqual(reponse.status_code, 200)

    def test_didacticiel_marque_le_profil_comme_vu(self):
        self.client.login(username="bob", password="motdepasse123")
        self.client.post(reverse("game:didacticiel"))
        self.user.profile.refresh_from_db()
        self.assertTrue(self.user.profile.a_vu_tutoriel)

    def test_classement_accessible_si_connecte(self):
        self.client.login(username="bob", password="motdepasse123")
        reponse = self.client.get(reverse("game:classement"))
        self.assertEqual(reponse.status_code, 200)

    def test_creation_partie_cree_une_session_et_un_joueur_hote(self):
        self.client.login(username="bob", password="motdepasse123")
        reponse = self.client.post(reverse("game:creer_partie"), {"mise": 100})
        session = GameSession.objects.get()
        self.assertRedirects(reponse, reverse("game:table", args=[session.pk]))
        self.assertTrue(session.joueurs.filter(user=self.user).exists())

    def test_rejoindre_par_code_fonctionne(self):
        session = GameSession.objects.create(hote=self.autre, mise=100)
        Player.objects.create(user=self.autre, game_session=session, position=0)
        self.client.login(username="bob", password="motdepasse123")
        reponse = self.client.post(reverse("game:rejoindre_par_code"), {"code": session.code})
        self.assertRedirects(reponse, reverse("game:table", args=[session.pk]))
        self.assertTrue(session.joueurs.filter(user=self.user).exists())

    def test_rejoindre_par_code_invalide_redirige_avec_message(self):
        self.client.login(username="bob", password="motdepasse123")
        reponse = self.client.post(reverse("game:rejoindre_par_code"), {"code": "INEXISTANT"})
        self.assertRedirects(reponse, reverse("game:accueil"))

    def test_seul_hote_peut_demarrer_la_partie(self):
        session = GameSession.objects.create(hote=self.user)
        Player.objects.create(user=self.user, game_session=session)
        self.client.login(username="marie", password="motdepasse123")
        reponse = self.client.post(reverse("game:demarrer_partie", args=[session.pk]))
        # 404 car get_object_or_404 filtre sur hote=request.user
        self.assertEqual(reponse.status_code, 404)

    def test_tirer_sans_authentification_est_refuse(self):
        session = GameSession.objects.create(hote=self.user)
        reponse = self.client.post(reverse("game:action_tirer", args=[session.pk]))
        self.assertEqual(reponse.status_code, 302)  # redirection vers login

(function () {
  "use strict";

  function getCookie(name) {
    const match = document.cookie.match(new RegExp("(^| )" + name + "=([^;]+)"));
    return match ? decodeURIComponent(match[2]) : null;
  }

  async function envoyerAction(url, donnees) {
    const boutons = document.querySelectorAll("[data-action-jeu]");
    boutons.forEach((b) => (b.disabled = true));
    try {
      const options = {
        method: "POST",
        headers: {
          "X-CSRFToken": getCookie("csrftoken"),
          "X-Requested-With": "XMLHttpRequest",
        },
      };
      if (donnees) {
        options.headers["Content-Type"] = "application/x-www-form-urlencoded";
        options.body = new URLSearchParams(donnees).toString();
      }
      const reponse = await fetch(url, options);
      const data = await reponse.json();
      if (!reponse.ok || !data.ok) {
        afficherErreur(data.erreur || "Action refusee.");
        boutons.forEach((b) => (b.disabled = false));
        return;
      }
      window.location.reload();
    } catch (err) {
      afficherErreur("Connexion perdue avec la table.");
      boutons.forEach((b) => (b.disabled = false));
    }
  }

  function afficherErreur(texte) {
    const zone = document.querySelector("[data-erreur-jeu]");
    if (zone) {
      zone.textContent = texte;
      zone.hidden = false;
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    const btnTirer = document.querySelector("[data-action='tirer']");
    const btnRester = document.querySelector("[data-action='rester']");
    if (btnTirer) btnTirer.addEventListener("click", () => envoyerAction(btnTirer.dataset.url));
    if (btnRester) btnRester.addEventListener("click", () => envoyerAction(btnRester.dataset.url));

    // Boutons de choix de la valeur du Fou (1 ou 10 points).
    document.querySelectorAll("[data-joker-valeur]").forEach((bouton) => {
      bouton.addEventListener("click", () =>
        envoyerAction(bouton.dataset.url, {
          carte_id: bouton.dataset.carteId,
          valeur: bouton.dataset.jokerValeur,
        })
      );
    });

    // Rafraichissement discret : on evite de recharger si la personne est en train
    // de taper dans un champ (mise, pseudo, code...) pour ne pas l'interrompre.
    function rafraichirSiInactif() {
      const actif = document.activeElement;
      const enTrainDeTaper = actif && (actif.tagName === "INPUT" || actif.tagName === "TEXTAREA");
      if (!enTrainDeTaper) window.location.reload();
    }

    const zoneAutoRefresh = document.querySelector("[data-auto-refresh]");
    if (zoneAutoRefresh) {
      setInterval(rafraichirSiInactif, 4000);
    }

    // Liste des tables en attente sur le salon : rythme plus doux, moins intrusif.
    const zoneAutoRefreshLent = document.querySelector("[data-auto-refresh-lent]");
    if (zoneAutoRefreshLent) {
      setInterval(rafraichirSiInactif, 8000);
    }

    // Bouton "Copier le code" de la salle d'attente.
    const boutonCopier = document.querySelector("[data-copier-code]");
    if (boutonCopier) {
      boutonCopier.addEventListener("click", async () => {
        const code = boutonCopier.dataset.copierCode;
        try {
          await navigator.clipboard.writeText(code);
        } catch (err) {
          // Copie manuelle si l'API Clipboard est indisponible (contexte non securise, vieux navigateur...).
          const zoneTemp = document.createElement("textarea");
          zoneTemp.value = code;
          document.body.appendChild(zoneTemp);
          zoneTemp.select();
          document.execCommand("copy");
          document.body.removeChild(zoneTemp);
        }
        boutonCopier.textContent = "Code copie !";
        boutonCopier.classList.add("copie");
        setTimeout(() => {
          boutonCopier.textContent = "Copier le code";
          boutonCopier.classList.remove("copie");
        }, 2000);
      });
    }

    // Ecran de victoire / defaite : confettis + compteurs animes.
    const overlay = document.querySelector("[data-overlay-resultat]");
    if (overlay) {
      const jetonsAvant = parseInt(overlay.dataset.jetonsAvant, 10);
      const jetonsApres = parseInt(overlay.dataset.jetonsApres, 10);
      const xpAvant = parseInt(overlay.dataset.xpAvant, 10);
      const xpApres = parseInt(overlay.dataset.xpApres, 10);
      const aMonteDeNiveau = overlay.dataset.aMonteDeNiveau === "1";

      if (overlay.classList.contains("overlay-resultat--gagne")) {
        const conteneurConfettis = overlay.querySelector("[data-confettis]");
        const couleurs = ["#c6a15b", "#e6cd94", "#7a2333", "#f3ecdc", "#6fae7f"];
        for (let i = 0; i < 60; i++) {
          const piece = document.createElement("span");
          piece.className = "confetti-piece";
          piece.style.left = Math.random() * 100 + "%";
          piece.style.background = couleurs[Math.floor(Math.random() * couleurs.length)];
          piece.style.animationDuration = 2 + Math.random() * 1.5 + "s";
          piece.style.animationDelay = Math.random() * 0.6 + "s";
          conteneurConfettis.appendChild(piece);
        }
      }

      function animerCompteur(element, depart, arrivee, duree) {
        const debut = performance.now();
        function etape(maintenant) {
          const t = Math.min(1, (maintenant - debut) / duree);
          const valeur = Math.round(depart + (arrivee - depart) * t);
          element.textContent = valeur;
          if (t < 1) requestAnimationFrame(etape);
        }
        requestAnimationFrame(etape);
      }

      const elJetons = overlay.querySelector("[data-compteur-jetons]");
      if (elJetons) animerCompteur(elJetons, jetonsAvant, jetonsApres, 1100);

      const elXpBarre = overlay.querySelector("[data-xp-remplissage]");
      if (elXpBarre) {
        const pourcentageAvant = xpAvant % 100;
        const pourcentageApres = aMonteDeNiveau ? 100 : xpApres % 100;
        elXpBarre.style.width = pourcentageAvant + "%";
        requestAnimationFrame(() => {
          setTimeout(() => { elXpBarre.style.width = pourcentageApres + "%"; }, 150);
        });
      }

      if (aMonteDeNiveau) {
        const elNiveauUp = overlay.querySelector("[data-niveau-up]");
        if (elNiveauUp) setTimeout(() => { elNiveauUp.hidden = false; }, 900);
      }

      const boutonFermer = overlay.querySelector("[data-fermer-overlay]");
      if (boutonFermer) {
        boutonFermer.addEventListener("click", () => overlay.remove());
      }
    }
  });
})();

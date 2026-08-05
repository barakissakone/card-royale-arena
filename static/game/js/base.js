(function () {
  "use strict";

  // Empeche la double soumission d'un formulaire (double-clic, ou clic pendant
  // le chargement) : des qu'un formulaire est envoye, ses boutons de soumission
  // sont desactives pour ne plus pouvoir declencher un second envoi.
  document.addEventListener("submit", (evenement) => {
    const formulaire = evenement.target;
    if (!(formulaire instanceof HTMLFormElement)) return;
    const boutons = formulaire.querySelectorAll(
      "button[type='submit'], input[type='submit'], button:not([type])"
    );
    // On desactive au tour suivant pour laisser le navigateur capturer les
    // valeurs du formulaire (y compris celle du bouton cliquer via formaction).
    setTimeout(() => {
      boutons.forEach((bouton) => {
        bouton.disabled = true;
      });
    }, 0);
  });
})();

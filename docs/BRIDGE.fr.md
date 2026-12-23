# Pont ESP32

Pilotez des ampoules Lepro depuis une page web sur votre Wi-Fi, sans Home
Assistant. [← Retour au projet](https://github.com/deca1111/open-lepro-lights/blob/main/README.fr.md) · [English](https://github.com/deca1111/open-lepro-lights/blob/main/docs/BRIDGE.md)

## Fonctions

- Jusqu'à **3 ampoules** par pont, trouvées par une recherche Bluetooth et
  ajoutées depuis la page.
- Page web pour téléphone et ordinateur, en français ou en anglais :
  interrupteur, luminosité, blanc
  chaud ou froid, roue de couleur et couleurs prêtes, « tout allumer / tout
  éteindre », renommer, faire clignoter pour repérer une ampoule.
- Fonctionne sur votre Wi-Fi à l'adresse **http://lepro.local**, ou sur son
  propre réseau de configuration la première fois.
- Relit l'état réel de chaque ampoule à la connexion.
- **Bouton BOOT** de la carte : appui court pour tout allumer ou éteindre,
  appui long pour changer de couleur.
- Console série pour tester et déboguer.
- Pas de cloud, pas de compte, rien ne sort de chez vous.

## Matériel

- Une carte **ESP32-C3**. Développé sur une « ESP32-C3 Super Mini »
  (environ 3 €) ; toute ESP32-C3 devrait convenir.
- Un câble USB de données et un ordinateur avec Chrome ou Edge (ou
  [PlatformIO](https://platformio.org/) pour compiler depuis les sources).
- Un Wi-Fi 2,4 GHz (l'ESP32-C3 ne gère pas le 5 GHz).

## Installation

**Depuis le navigateur (le plus simple) :** ouvrez
l'[installateur web](https://deca1111.github.io/open-lepro-lights/?lang=fr) dans Chrome ou Edge sur un ordinateur,
branchez la carte et appuyez sur **Installer**. À la fin, choisissez
**Logs & console** : le mot de passe du réseau de configuration s'affiche en
moins de 5 secondes (n'appuyez pas sur *Reset device*, il coupe la console
sur ces cartes). Vous pouvez aussi télécharger l'image de la
[dernière version](https://github.com/deca1111/open-lepro-lights/releases/latest) et la flasher à l'adresse 0 avec
n'importe quel outil pour ESP32.

**Depuis les sources**, avec [PlatformIO](https://platformio.org/) :

```sh
git clone https://github.com/deca1111/open-lepro-lights.git
cd open-lepro-lights/firmware
pio run -t upload        # compiler et flasher
pio device monitor       # voir les messages (115200 bauds)
```

Facultatif, pour développer : copiez `firmware/src/wifi_secrets.example.h` en
`firmware/src/wifi_secrets.h` et indiquez-y votre Wi-Fi. Ce fichier est ignoré par
git.

## Première configuration

1. Branchez la carte. Sans Wi-Fi configuré, elle ouvre son propre réseau
   **`lepro-XXXX`**. Le mot de passe est **affiché dans le moniteur série**
   toutes les 5 secondes, jusqu'à ce qu'un téléphone s'y connecte (il est tiré
   au hasard, différent pour chaque carte).
2. Connectez votre téléphone à ce réseau. La page de configuration s'ouvre
   toute seule (sinon, allez sur http://192.168.4.1).
3. Indiquez votre Wi-Fi dans **Réglages → Wi-Fi**. Le pont l'essaie en gardant
   son réseau de configuration ouvert, et la page vous dit si ça a marché (ou
   pourquoi). Une fois connecté, il enregistre le Wi-Fi, redémarre et le rejoint.
4. De retour sur votre Wi-Fi, ouvrez **http://lepro.local** (ou l'adresse IP
   affichée dans le moniteur série).
5. Faites clignoter l'ampoule en bleu
   ([comment faire](https://github.com/deca1111/open-lepro-lights/blob/main/README.fr.md#connecter-une-ampoule)), fermez l'app Lepro, ouvrez
   **Réglages** et appuyez sur **Ajouter** à côté de l'ampoule trouvée : le
   pont la configure et elle arrête de clignoter. La plus proche a le plus de
   barres ; une fois les ampoules ajoutées, **Faire clignoter** permet de
   savoir laquelle est laquelle. Une ampoule déjà configurée peut être ajoutée
   sans réinitialisation.

Pour changer de Wi-Fi plus tard, restez appuyé **5 secondes sur BOOT** : le
réseau de configuration se rouvre (la LED clignote vite).

> La page suit la langue du téléphone (français ou anglais). Ajoutez
> `?lang=fr` ou `?lang=en` à l'adresse pour en forcer une.

## Bouton et LED de la carte

| Action | Effet |
|---|---|
| Appui court sur BOOT | tout allumer / tout éteindre |
| Appui long (plus de 0,6 s) | couleur suivante sur toutes les ampoules |
| Appui de 5 s | ouvrir le réseau de configuration Wi-Fi |

LED : fixe quand toutes les ampoules sont connectées, clignotement lent
pendant la connexion, clignotement rapide quand le réseau de configuration
est ouvert.

## Console série

Tapez `help` dans le moniteur série. Quelques commandes :

```
list                  ampoules ajoutées et à proximité
scan                  rechercher des ampoules pendant 20 s
add <mac> [nom]       ajouter une ampoule
1 on | 1 off | 1 t    allumer, éteindre, basculer l'ampoule 1
1 w 800 0             blanc, luminosité 800/1000, le plus chaud
1 c 120               couleur, teinte 120 (vert)
wifi                  état du Wi-Fi et mot de passe de configuration
v                     afficher les trames échangées
```

## Sécurité

- **Le pont n'expose pas votre Wi-Fi.** Les ampoules ne peuvent pas atteindre
  le réseau à travers lui : le pont se contente de leur envoyer des commandes
  et de lire leur état.
- **Tout appareil de votre Wi-Fi peut utiliser la page**, comme pour la
  plupart des objets connectés. Les autres sites web ne peuvent pas lui
  envoyer de commandes : chaque demande doit venir de la page du pont et de
  son adresse.
- **Le réseau de configuration** ne s'ouvre que s'il n'y a pas de Wi-Fi qui
  fonctionne, ou après 5 s d'appui sur BOOT. Son mot de passe est tiré au
  hasard pour chaque carte. Si votre box redémarre, le pont réessaie votre
  Wi-Fi au lieu de rouvrir le réseau de configuration.
- Quelqu'un qui a la carte en main peut relire votre mot de passe Wi-Fi dans
  sa mémoire, comme sur presque tout objet connecté.

## Dépannage

- **Le pont ne rejoint pas mon Wi-Fi.** Vérifiez que le réseau est en
  2,4 GHz et que le nom est exact : le moniteur série liste les réseaux qu'il
  voit. Les cartes Super Mini ont une antenne faible ; le pont réduit déjà sa
  puissance d'émission, ce qui aide beaucoup.
- **Une ampoule affiche « Hors de portée ou éteinte au mur ».** Vérifiez son
  interrupteur, fermez l'app Lepro sur tous les téléphones, rapprochez le
  pont, ou coupez puis rallumez l'ampoule.
- **http://lepro.local ne s'ouvre pas.** Certains téléphones Android ne
  gèrent pas les noms en `.local` : utilisez l'adresse IP affichée dans le
  moniteur série et dans **Réglages → Wi-Fi**.

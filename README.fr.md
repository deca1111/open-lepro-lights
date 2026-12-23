# Open Lepro Lights

**Pilotez vos ampoules connectées Lepro en local : sans app, sans cloud, prêtes
pour votre domotique.**

[🇬🇧 English version](https://github.com/deca1111/open-lepro-lights/blob/main/README.md)

**[⚡ Installer depuis le navigateur](https://deca1111.github.io/open-lepro-lights/?lang=fr)** (Chrome ou Edge sur
ordinateur) : branchez une ESP32-C3, cliquez sur Installer, c'est fini. Aucun outil à installer.

Pilotez vos **ampoules connectées Lepro en Bluetooth** (testé sur la
**Lepro B1**) depuis une **carte ESP32-C3 à 3 €**, **sans l'app Lepro et sans
le cloud**. Le pont parle aux ampoules en Bluetooth basse consommation et
vous offre une page web sur votre Wi-Fi : allumer, éteindre, luminosité,
blanc chaud ou froid et roue de couleur, depuis n'importe quel téléphone ou
ordinateur.

<p align="center"><img src="https://raw.githubusercontent.com/deca1111/open-lepro-lights/main/docs/screenshot.png" width="300" alt="Page web du pont sur téléphone : interrupteur, luminosité, roue de couleur"></p>

Les ampoules Lepro ne fonctionnent qu'avec l'app Lepro, ou avec Alexa et
Google Home en passant par le cloud de Lepro. Rien d'officiel pour Home
Assistant, HomeKit ou Matter. Ce projet est une première étape pour y
remédier : le protocole Bluetooth est [documenté](https://github.com/deca1111/open-lepro-lights/blob/main/docs/PROTOCOL.md) (en
anglais), le pont pilote les ampoules entièrement sur votre réseau local, et
une [intégration Home Assistant](#home-assistant) (bêta) fait de même sans
matériel en plus.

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

## Home Assistant

Une intégration personnalisée permet à Home Assistant de piloter les
ampoules directement en Bluetooth, sans cloud et sans compte. Elle est
**nouvelle dans la version 0.3.0 et en bêta** : le protocole et le pilotage
des ampoules sont testés sur une Lepro B1 (firmware 2.0.23), mais
l'intégration elle-même a besoin de plus de tests. N'hésitez pas à
[ouvrir un ticket](https://github.com/deca1111/open-lepro-lights/issues) avec vos retours, en joignant les
diagnostics (**Paramètres → Appareils et services →** l'appareil **→
Télécharger les diagnostics**).

**Prérequis :** Home Assistant 2025.3 ou plus récent avec le Bluetooth, soit un adaptateur local,
soit un [proxy Bluetooth ESPHome](https://esphome.io/components/bluetooth_proxy.html)
avec connexions actives.

**1. Installez l'intégration** (une seule fois) :

*Home Assistant 2026.11 ou plus récent :*

1. Ouvrez **Paramètres → Marketplace** et choisissez l'ajout par lien (**Add
   from link**, en haut à droite).
2. Collez `https://github.com/deca1111/open-lepro-lights` et ajoutez-le. Home
   Assistant demande de connecter un compte GitHub gratuit, nécessaire pour
   les projets qui ne sont pas encore dans son catalogue.
3. Ouvrez **Open Lepro Lights** dans la liste et installez-la.

*Versions plus anciennes, avec [HACS](https://hacs.xyz/) :* ouvrez le menu
**⋮** (en haut à droite) → **Dépôts personnalisés**, collez la même adresse,
choisissez le type **Intégration** et ajoutez-le. Téléchargez **Open Lepro
Lights**, puis redémarrez Home Assistant.

**2. Ajoutez votre ampoule :**

1. Faites clignoter l'ampoule en bleu, voir
   [ci-dessous](#connecter-une-ampoule).
2. Elle apparaît dans **Paramètres → Appareils et services** comme appareil
   découvert. Sinon, utilisez **Ajouter une intégration → Open Lepro Lights**.
3. Validez. L'ampoule arrête de clignoter : elle est prête.

**Pas de Bluetooth près des ampoules ?** Une carte ESP32 à 3 $ avec le
[proxy Bluetooth d'ESPHome](https://esphome.io/components/bluetooth_proxy.html)
prête son Bluetooth à Home Assistant. Ce n'est pas le pont de ce projet : une
carte fait tourner l'un ou l'autre. Si la carte reste muette après son
installation par USB, débranchez-la puis rebranchez-la.

### Connecter une ampoule

**Vous n'avez jamais besoin de l'app Lepro.** Une ampoule qui **clignote en
bleu** attend d'être configurée, et Home Assistant (ou le pont ESP32) s'en
charge quand vous l'ajoutez.

- **Ampoule neuve :** vissez-la et allumez-la. Elle devrait déjà clignoter en
  bleu.
- **Ampoule déjà utilisée avec l'app Lepro :** réinitialisez-la. Éteignez-la,
  attendez 2 secondes, rallumez-la, et recommencez 3 ou 4 fois jusqu'à ce
  qu'elle clignote en bleu. Cela la retire de l'app Lepro.

Ajoutez vos ampoules une par une, pour savoir laquelle est laquelle.

**Une ampoule qui marche déjà avec l'app Lepro peut aussi se passer de
réinitialisation.** Dans Home Assistant, appuyez sur **Faire clignoter** pour
la reconnaître, puis :

- **Ajouter** la garde aussi dans l'app Lepro (un seul des deux peut être
  connecté à la fois) ;
- **Désappairer et ajouter** la retire de l'app Lepro, pour Home Assistant
  seulement. Vérifiez que c'est bien la vôtre : celle d'un voisin peut
  apparaître aussi.

Si vous réinitialisez une ampoule déjà présente dans Home Assistant ou dans le
pont, supprimez-la puis ajoutez-la de nouveau.

Au bout de quelques minutes, une ampoule arrête de clignoter et s'allume en
blanc chaud. Elle attend toujours : ajoutez-la normalement.

### Retirer une ampoule

Supprimez-la dans Home Assistant (ou appuyez sur **Retirer** dans la page du
pont) pendant qu'elle est allumée. Si c'est Home Assistant ou le pont qui l'a
configurée, elle clignote de nouveau en bleu, prête à servir
ailleurs (Home Assistant peut proposer de la rajouter : ignorez-le). Si c'est
l'app Lepro qui l'a configurée, elle continue de fonctionner avec l'app. Si
elle était hors de portée ou éteinte, réinitialisez-la à la main comme
ci-dessus.

Chaque ampoule devient une lumière avec allumage, luminosité, température de
blanc et couleur. L'intégration se connecte à la demande et se déconnecte
après 15 s d'inactivité. L'état est relu toutes les 5 minutes : un
changement fait dans l'app Lepro ou avec un interrupteur mural apparaît donc
dans les 5 minutes. Tant que l'état n'a pas pu être lu, la lumière est
affichée comme inconnue et relue chaque minute. La bibliothèque utilisée est
publiée sous le nom
[`lepro-ble`](https://github.com/deca1111/open-lepro-lights/blob/main/python/README.md) et s'installe automatiquement.

**N'utilisez pas le pont ESP32 et Home Assistant sur la même ampoule :** une
ampoule n'accepte qu'une connexion Bluetooth à la fois. Fermer l'app Lepro
aide aussi. Apple Maison devrait ensuite fonctionner via le pont HomeKit de
Home Assistant (pas encore testé).

## Compatibilité

| Ampoule | Firmware | État |
|---|---|---|
| Lepro B1 | 2.0.23 | ✅ fonctionne |
| Autres ampoules Lepro pilotées en Bluetooth par l'app Lepro | ? | probablement, [dites-le-nous](https://github.com/deca1111/open-lepro-lights/issues) |

L'ampoule doit être à portée Bluetooth du pont, ou de l'adaptateur ou du
proxy de Home Assistant (même pièce ou pièce voisine). **Fermez l'app Lepro**
pendant que le pont fonctionne : il garde une connexion ouverte avec chaque
ampoule. L'intégration Home Assistant est en bêta, voir plus haut.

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
   ([comment faire](#connecter-une-ampoule)), fermez l'app Lepro, ouvrez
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

- **Les ampoules elles-mêmes ne sont pas protégées.** N'importe qui à portée
  Bluetooth qui connaît le protocole, ou qui a l'app Lepro, peut les piloter.
  C'était déjà le cas avant ce projet.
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

## Fonctionnement

Le pont se connecte à chaque ampoule, ouvre une session chiffrée, puis envoie
de petites commandes JSON comme `{"d1":1}`. Le protocole complet est décrit
dans [docs/PROTOCOL.md](https://github.com/deca1111/open-lepro-lights/blob/main/docs/PROTOCOL.md).

```
docs/PROTOCOL.md         le protocole Bluetooth des ampoules Lepro
firmware/                le pont ESP32 (projet PlatformIO)
  lib/LeproBLE/          bibliothèque réutilisable : protocole (trames, CRC, AES) et client d'ampoule
  src/                   gestion des ampoules, Wi-Fi, page et API web, console
  web/index.html         la page web, intégrée au firmware
custom_components/lepro_ble/   l'intégration Home Assistant
hacs.json                métadonnées HACS
python/                  la bibliothèque Python lepro-ble (PyPI) et son outil en ligne de commande
tests/                   tests de l'intégration Home Assistant
```

La bibliothèque `LeproBLE` ne dépend pas du reste et peut servir dans
d'autres projets ESP32 (un interrupteur mural, par exemple). La bibliothèque
Python `lepro-ble` rend le même service aux projets Python :
`pip install lepro-ble`.

## Feuille de route

- ✅ Intégration **Home Assistant** (bêta), qui utilise le Bluetooth de Home
  Assistant (ou des proxys Bluetooth ESPHome), sans matériel en plus. Apple
  Maison devrait fonctionner via le pont HomeKit de Home Assistant (pas
  encore testé).
- Boutons muraux sur pile qui parlent au pont (ESP-NOW).
- HomeKit directement sur le pont.

## Dépannage

- **Le pont ne rejoint pas mon Wi-Fi.** Vérifiez que le réseau est en
  2,4 GHz et que le nom est exact : le moniteur série liste les réseaux qu'il
  voit. Les cartes Super Mini ont une antenne faible ; le pont réduit déjà sa
  puissance d'émission, ce qui aide beaucoup.
- **Home Assistant ne trouve pas une ampoule, ou son état reste inconnu.**
  Fermez l'app Lepro sur tous les téléphones, vérifiez que l'ampoule est à
  portée, puis réinitialisez-la jusqu'à ce qu'elle clignote en bleu et
  ajoutez-la (de nouveau) : voir
  [Connecter une ampoule](#connecter-une-ampoule).
- **Une ampoule affiche « Hors de portée ou éteinte au mur ».** Vérifiez son
  interrupteur, fermez l'app Lepro sur tous les téléphones, rapprochez le
  pont, ou coupez puis rallumez l'ampoule.
- **http://lepro.local ne s'ouvre pas.** Certains téléphones Android ne
  gèrent pas les noms en `.local` : utilisez l'adresse IP affichée dans le
  moniteur série et dans **Réglages → Wi-Fi**.

## Contribuer

Les tickets et pull requests sont les bienvenus, en particulier :

- des retours sur d'autres modèles Lepro (modèle, firmware, ça marche ?) ;
- des captures Bluetooth des fonctions pas encore couvertes (scènes, mode
  musique) ;
- des traductions de la page web dans d'autres langues.

## Avertissement

Projet indépendant, **sans lien avec Lepro ni approuvé par Lepro**. « Lepro »
est une marque de son propriétaire. Le protocole a été documenté à partir du
trafic Bluetooth, pour l'interopérabilité avec des appareils dont vous êtes
propriétaire. Aucun code de Lepro n'est inclus. Utilisation à vos risques.

## Licence

[MIT](https://github.com/deca1111/open-lepro-lights/blob/main/LICENSE)

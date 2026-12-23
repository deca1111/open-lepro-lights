<div align="center">

<img src="https://raw.githubusercontent.com/deca1111/open-lepro-lights/main/docs/images/banner.fr.png" alt="Open Lepro Lights. Reprenez vos lumières en main. Sans cloud, sans compte, sans app." width="100%">

[![Release](https://img.shields.io/github/v/release/deca1111/open-lepro-lights?style=flat-square&label=release&color=0b6fa8)](https://github.com/deca1111/open-lepro-lights/releases/latest)
[![Home Assistant 2025.3+](https://img.shields.io/badge/Home%20Assistant-2025.3%2B-18bcf2?style=flat-square&logo=homeassistant&logoColor=white)](https://www.home-assistant.io/)
[![Cloud: none](https://img.shields.io/badge/cloud-none-c22750?style=flat-square)](#pourquoi-en-local)
[![MIT](https://img.shields.io/github/license/deca1111/open-lepro-lights?style=flat-square&color=231a33)](https://github.com/deca1111/open-lepro-lights/blob/main/LICENSE)

[English](https://github.com/deca1111/open-lepro-lights/blob/main/README.md) · **Français**

</div>

# Open Lepro Lights

**Pilotez vos ampoules connectées Lepro en Bluetooth, depuis chez vous. Sans
cloud, sans compte, sans l'app Lepro.**

## Deux façons de l'utiliser

| | 🏠 [**Home Assistant**](#home-assistant) | 🔌 [**Pont ESP32**](#pont-esp32) |
|:--|:--|:--|
| **Pour vous si** | vous utilisez Home Assistant | vous voulez une simple page web |
| **Il vous faut** | du Bluetooth dans Home Assistant | une carte ESP32-C3 à 3 $ |
| **Vous obtenez** | tableaux de bord, automatisations, voix | `http://lepro.local` sur tous vos appareils |
| | [**Installer l'intégration →**](#home-assistant) | [**Installer depuis le navigateur →**](https://deca1111.github.io/open-lepro-lights/) |

## Pourquoi en local

<img src="https://raw.githubusercontent.com/deca1111/open-lepro-lights/main/docs/images/local.fr.png" alt="Avec une intégration cloud, les commandes sortent de chez vous, passent par les serveurs de Lepro et reviennent. Avec Open Lepro Lights, Home Assistant parle directement à l'ampoule en Bluetooth." width="100%">

Les autres intégrations Lepro pour Home Assistant se connectent à votre compte
Lepro et font passer chaque commande par les serveurs de Lepro. Celle-ci parle
directement à l'ampoule.

| | Open Lepro Lights | Intégrations cloud |
|:--|:--|:--|
| **Sans compte Lepro** | ✅ | ❌ e-mail et mot de passe |
| **Sans l'app Lepro** | ✅ même pour une ampoule neuve | ❌ nécessaire à la configuration |
| **Les commandes restent chez vous** | ✅ Bluetooth direct | ❌ par les serveurs de Lepro |
| **Marche sans internet** | ✅ | ❌ |
| **Aucun service externe pour vous suivre** | ✅ il n'y a pas de serveur | ❔ dépend du service cloud |
| **Scènes et effets** | 🔜 [aidez-nous](#votre-appareil-nest-pas-dans-la-liste-) | ✅ |
| **Rubans, lampes, prises** | 🔜 [demandez le vôtre](#votre-appareil-nest-pas-dans-la-liste-) | ✅ |

## Home Assistant

<p align="center"><img src="https://raw.githubusercontent.com/deca1111/open-lepro-lights/main/docs/images/home-assistant.png" width="640" alt="Une ampoule Lepro dans Home Assistant : luminosité, roue des couleurs et température de blanc"></p>

Allumage, luminosité, blanc chaud à froid et couleurs. Home Assistant trouve
l'ampoule tout seul, vous n'avez qu'à valider.

> **Bêta.** Testée sur une Lepro B1 avec Home
> Assistant 2026.2 et 2026.12. [Dites-nous comment ça se passe](https://github.com/deca1111/open-lepro-lights/issues),
> en bien ou en mal.

**Il vous faut** Home Assistant 2025.3 ou plus récent avec du Bluetooth : un
adaptateur local, ou un
[proxy Bluetooth ESPHome](https://esphome.io/components/bluetooth_proxy.html).

**1. Installez l'intégration** (une seule fois) :

[![Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=deca1111&repository=open-lepro-lights&category=integration)

*Home Assistant 2026.11 ou plus récent :* cliquez sur le bouton ci-dessus, ou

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
- **Ampoule déjà utilisée avec l'app Lepro :** pas besoin de la réinitialiser.
  Elle apparaît telle quelle dans Home Assistant : appuyez sur **Faire
  clignoter** pour la reconnaître (celle d'un voisin peut apparaître aussi),
  puis sur **Ajouter**. Ensuite,
  [supprimez-la de l'app Lepro](#une-seule-connexion-à-la-fois).
- **Ampoule qui n'apparaît pas :** fermez l'app Lepro. Si cela ne suffit pas,
  réinitialisez l'ampoule : éteignez-la, attendez 2 secondes, rallumez-la, et
  recommencez 3 ou 4 fois jusqu'à ce qu'elle clignote en bleu.

Ajoutez vos ampoules une par une, pour savoir laquelle est laquelle.

Si vous réinitialisez une ampoule déjà présente dans Home Assistant ou dans le
pont, supprimez-la puis ajoutez-la de nouveau.

Au bout de quelques minutes, une ampoule arrête de clignoter et s'allume en
blanc chaud. Elle attend toujours : ajoutez-la normalement.

### Une seule connexion à la fois

**Une ampoule n'accepte qu'une connexion Bluetooth à la fois.** Cela vient de
l'ampoule, pas de Home Assistant ni de ce projet. Celui qui est connecté a
l'ampoule, les autres doivent attendre.

**Donc, quand l'app Lepro est ouverte, elle peut garder l'ampoule pour elle.**
Home Assistant ne peut alors plus la joindre. La lumière devient
**indisponible** quand vous essayez de l'utiliser, et **Paramètres →
Réparations** vous explique pourquoi. Rien n'est cassé.

- **Pour la récupérer :** fermez complètement l'app Lepro. Home Assistant
  réessaie environ toutes les 30 secondes, et la lumière revient toute seule.
- **Pour être tranquille :** supprimez l'ampoule de l'app Lepro. Sinon, l'app la
  reprend chaque fois que vous l'ouvrez, même pour un autre appareil. Coupez
  d'abord le Bluetooth du téléphone : l'app pourrait réinitialiser l'ampoule en
  la supprimant. Si elle clignote en bleu ensuite, supprimez-la dans Home
  Assistant et ajoutez-la de nouveau.

**L'app est fermée et la lumière reste indisponible ?** L'ampoule est alors
éteinte, hors de portée Bluetooth, ou utilisée par autre chose, comme le pont
ESP32. N'utilisez pas le pont et Home Assistant sur la même ampoule.

**Pourquoi l'app peut-elle reprendre l'ampoule ?** Les ampoules n'ont pas de
propriétaire. En configurer une ne la réserve ni à une app, ni à Home
Assistant : tout ce qui est à portée Bluetooth peut s'y connecter quand la place
est libre.

### Retirer une ampoule

Supprimez-la dans Home Assistant (ou appuyez sur **Retirer** dans la page du
pont) pendant qu'elle est allumée. Si c'est Home Assistant ou le pont qui l'a
configurée, elle clignote de nouveau en bleu, prête à servir
ailleurs (Home Assistant peut proposer de la rajouter : ignorez-le). Si c'est
l'app Lepro qui l'a configurée, elle continue de fonctionner avec l'app. Si
elle était hors de portée ou éteinte, réinitialisez-la à la main comme
ci-dessus.

### Bon à savoir

Chaque ampoule devient une lumière avec allumage, luminosité, température de
blanc et couleur. L'intégration se connecte à la demande et se déconnecte
après 15 s d'inactivité. L'état est relu toutes les 5 minutes : un
changement fait dans l'app Lepro ou avec un interrupteur mural apparaît donc
dans les 5 minutes. Tant que l'état n'a pas pu être lu, la lumière est
affichée comme inconnue et relue chaque minute. La bibliothèque utilisée est
publiée sous le nom
[`lepro-ble`](https://github.com/deca1111/open-lepro-lights/blob/main/python/README.md) et s'installe automatiquement.

Apple Maison devrait fonctionner via le pont HomeKit de
Home Assistant (pas encore testé).

## Pont ESP32

<img src="https://raw.githubusercontent.com/deca1111/open-lepro-lights/main/docs/screenshot.png" align="right" width="220" alt="Page web du pont sur un téléphone : interrupteur, luminosité, roue des couleurs">

Pas de Home Assistant ? Une **carte ESP32-C3 à 3 $** devient un petit pont avec
sa propre page web, en français ou en anglais :

- jusqu'à 3 ampoules, sur tous les téléphones et ordinateurs de votre Wi-Fi ;
- luminosité, blanc chaud à froid, roue des couleurs, tout allumer ou éteindre ;
- un bouton sur la carte pour commander toutes les ampoules ;
- les ampoules neuves configurées d'un geste, sans l'app Lepro.

**[Installez-le depuis votre navigateur](https://deca1111.github.io/open-lepro-lights/)**, avec Chrome ou Edge sur un
ordinateur : branchez la carte, cliquez sur Install, c'est fini.

[Configuration, bouton, console et dépannage →](https://github.com/deca1111/open-lepro-lights/blob/main/docs/BRIDGE.fr.md)

<br clear="right">

## Compatibilité

| Appareil | Firmware | État |
|:--|:--|:--|
| Ampoule **Lepro B1** | 2.0.23 | ✅ testée |
| Autres ampoules Bluetooth de l'app Lepro | | 🟡 marchent peut-être déjà : essayez et dites-le-nous |
| Rubans et lampes Bluetooth de l'app Lepro | | 🔜 sur demande |

### Votre appareil n'est pas dans la liste ?

**Dites-le-nous, et aidez à l'ajouter.** Le projet est ouvert à tous :

- **[Demandez votre appareil](https://github.com/deca1111/open-lepro-lights/issues/new?template=new-device.yml)** : un court formulaire, sans connaissance
  technique (vous pouvez répondre en français). Quelques essais sur votre
  appareil sont souvent ce qui manque.
- **[Proposez une pull request](https://github.com/deca1111/open-lepro-lights/pulls)** : le [protocole est documenté](https://github.com/deca1111/open-lepro-lights/blob/main/docs/PROTOCOL.md),
  et les nouveaux appareils, effets et traductions sont les bienvenus.

Seuls les appareils qui ont du Bluetooth peuvent marcher ainsi. Un appareil qui
n'a que du Wi-Fi demande une autre méthode.

L'ampoule doit être à portée Bluetooth : dans la même pièce ou la pièce
voisine.

## Dépannage

- **Une lumière est indisponible, ou ne répond pas.** Fermez l'app Lepro sur
  tous les téléphones : une ampoule n'accepte
  qu'[une seule connexion à la fois](#une-seule-connexion-à-la-fois).
- **Home Assistant ne trouve pas une ampoule, ou son état reste inconnu.**
  Fermez l'app Lepro sur tous les téléphones, vérifiez que l'ampoule est à
  portée, puis réinitialisez-la jusqu'à ce qu'elle clignote en bleu et
  ajoutez-la (de nouveau) : voir
  [Connecter une ampoule](#connecter-une-ampoule).

## Sécurité

- **Les ampoules elles-mêmes ne sont pas protégées.** N'importe qui à portée
  Bluetooth qui connaît le protocole, ou qui a l'app Lepro, peut les piloter.
  C'était déjà le cas avant ce projet.

## Fonctionnement

Home Assistant ou le pont se connecte à chaque ampoule en Bluetooth, ouvre une
session chiffrée, puis envoie de petites commandes JSON comme `{"d1":1}`. Le protocole complet est décrit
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

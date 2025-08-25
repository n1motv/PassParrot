# PassParrot 🔐🦜

> Gestionnaire de mots de passe **local/offline/portable**  en **PySide6**, avec chiffrement **Argon2id + HKDF + AES-256-GCM**, écriture atomique, thèmes dark/light, et **plugin navigateur** (Chrome/Edge) via hôte natif.

---
<p align="center">
  <img src="assets/logo.png" alt="logo" width="240"/>
</p>

## ✨ Fonctionnalités

- **Chiffrement moderne (v2)** : `Argon2id` (paramétrable) ⟶ clé dérivée mixée avec **keyfile** via **HKDF-SHA256** ⟶ **AES-256-GCM** (AEAD).
- **En-tête versionné** (magic + métadonnées KDF/HKDF/AEAD) pour migrations futures.
- **Écriture atomique** + (option) **backups rotatifs**.
- **Interface** PySide6 : recherche rapide, ajout/édition/suppression, audit (mots de passe faibles/réutilisés).
- **Thèmes** dark/light (QSS) + style soigné (icônes, hero/logo, status bar avec signature).
- **Auto-lock** avec minuterie + verrouillage manuel.
- **TOTP (2FA)** optionnel (génération du secret, URI, test).
- **Import/Export** CSV / JSON / export chiffré.
- **Plugin navigateur (MVP)** : extension Chrome/Edge + hôte natif (Native Messaging) avec canal **QLocalServer** sécurisé par **token**.
- **Batterie de tests `pytest`** (crypto, vault, import/export, registry/TOTP).

---

## 🗂️ Structure du projet (simplifiée)

```
src/
  PassParrot/
    __main__.py            # point d'entrée (python -m PassParrot)
    app.py                 # création QApplication, splash, thème
    crypto_vault.py        # format coffre v2 (Argon2id + HKDF + AES-GCM, header, atomic write)
    vault.py               # CRUD + load/save vault
    model.py               # Entry (to_dict / from_dict)
    ipc.py                 # QLocalServer pour plugin navigateur
    paths.py               # gestion du dossier de stockage portable
    registry.py, totp.py   # flags & helpers TOTP
    import_export.py       # CSV/JSON/export chiffré
    widgets/               # UI (MainWindow, dialogs...)
    resources/
      icons/logo.png
      themes/dark.qss, light.qss
browser_ext/
  manifest.json, background.js, content.js, popup.html, popup.js
native/
  pp_host.py               # hôte natif (Native Messaging)
  com.passparrot.host.json # manifeste host (à éditer pour votre chemin/ID)
tests/                     # tests pytest (optionnel)
```

---

## ✅ Prérequis

- **Python 3.10+**
- **Windows 10/11**, Linux ou macOS
- Outils :
  - `pip` / `venv`
  - (Option) `pyinstaller` (packaging exe)
  - (Option) Google Chrome / Microsoft Edge pour l’extension

### Dépendances Python

Créez un venv puis installez :
```bash
python -m venv .venv
# Windows
.\.venv\Scriptsctivate
# Linux/mac
source .venv/bin/activate

pip install -U pip wheel
pip install PySide6 cryptography argon2-cffi pyotp qrcode[pil] pillow
# optionnels mais recommandés
pip install pytest zxcvbn  # zxcvbn peut être installé comme 'zxcvbn'
# packaging (option)
pip install pyinstaller
```

> Si votre code importe `zxcvbn` sous la forme `from zxcvbn import zxcvbn`, le paquet PyPI s’appelle bien **`zxcvbn`**.

---

## 🚀 Lancer l’application

Depuis la racine du dépôt (là où se trouve `src/`):

```bash
# si le package n'est pas installé localement
set PYTHONPATH=%CD%\src      # Windows
# export PYTHONPATH=$PWD/src  # Linux/mac

python -m PassParrot
```

### DPI (Windows)
Si vous voyez un message du type *SetProcessDpiAwarenessContext failed*, vous pouvez ajouter un `qt.conf` à côté de l’exécutable (ou ajuster le manifest). Exemple :

```
[Platforms]
WindowsArguments = dpiawareness=permonitorv2
```
<p align="center">
  <img src="assets/exemple.png" alt="exemple"/>
</p>
---

## 🛡️ Modèle de sécurité (résumé)

- **KDF**: Argon2id (par défaut `time_cost=3`, `memory_cost=256MiB`, `parallelism=2..8` selon CPU).
- **HKDF-SHA256**: mix de `Argon2Key || keyfile` avec un `hkdf_salt` aléatoire (16 octets).
- **AEAD**: AES-256-GCM (`nonce` 12 octets), AAD vide (évolutif).
- **Header v2** (magic `PPVLT2` + longueur + JSON métadonnées).
- **Écriture atomique** (`.tmp` + `fsync` + `os.replace`).

---

## 🧩 Mode plugin navigateur (Chrome/Edge)

### 1) Lancer l’app une fois (création du token)

- Démarrez l’app (`python -m PassParrot`).
- Ouvrez **Settings → Portable / Storage → Open folder** et repérez le fichier **`ipc_token`**.

> L’app écrit ce token au lancement : il est utilisé pour autoriser la communication IPC locale.

### 2) Hôte natif

- Fichier : `native/pp_host.py` (peut être compilé en EXE avec PyInstaller) :
  ```bash
  py -m PyInstaller --onefile --name pp_host native\pp_host.py
  ```

- Manifeste : `native/com.passparrot.host.json`
  ```json
  {
    "name": "com.passparrot.host",
    "description": "PassParrot Native Messaging Host",
    "path": "D:\\AegisPass\\dist\\pp_host.exe",
    "type": "stdio",
    "allowed_origins": ["chrome-extension://__EXTENSION_ID__/"]
  }
  ```
  Remplacez `path` par **le chemin réel** de votre exécutable (ou `pp_host.py` en dev).

- Enregistrez le manifeste dans le **Registre Windows** (Chrome) :
  ```powershell
  New-Item -Path "HKCU:\Software\Google\Chrome\NativeMessagingHosts\com.passparrot.host" `
    -Value "D:\AegisPass\native\com.passparrot.host.json" -Force
  ```
  (Pour Edge : même clé sous `Software\Microsoft\Edge\NativeMessagingHosts\...`)

### 3) Extension Chrome/Edge

- Chargez `browser_ext/` en **mode développeur** via `chrome://extensions` → *Charger l’extension non empaquetée*.
- Récupérez l’**ID** de l’extension et remplacez `__EXTENSION_ID__` dans `com.passparrot.host.json`.
- Redémarrez Chrome/Edge (ou désactivez/réactivez l’extension).

### 4) Test

- Laissez l’app **ouverte et déverrouillée**.
- Ouvrez un site (ex. `https://github.com`) → cliquez l’icône **PassParrot**.  
  Vous devriez voir les entrées correspondantes et pouvoir **auto-remplir**.

#### Dépannage rapide

- **no_app / timeout** : l’app n’écoute pas l’IPC. Vérifiez que `MainWindow` démarre l’IPC (lecture de `ipc_token` + `start_ipc_server`).  
- **unauthorized** : l’hôte charge un **autre** token que celui généré par l’app. Assurez-vous qu’ils lisent **le même `ipc_token`** (même dossier de stockage).
- **bad_op** : l’opération envoyée par l’extension n’est pas reconnue (doit être `get_logins`).

---

## 🧪 Tests

Des tests **`pytest`** (non-GUI) couvrent la crypto, le vault, import/export, TOTP.  
Placez le dossier `tests/` à la racine :

```bash
pip install -U pytest
set PYTHONPATH=%CD%\src      # Windows
# export PYTHONPATH=$PWD/src # Linux/mac

pytest -q
```

Les tests redirigent automatiquement le stockage vers un **répertoire temporaire** pour éviter toute altération de vos données.

---

## 📦 Packaging (option)

Générez un exécutable **Windows** :
```bash
py -m PyInstaller --onefile --name PassParrot src\PassParrot\__main__.py ^
  --add-data "src\PassParrot\resources;PassParrot\resources"
```

> Pour inclure les thèmes/icônes, utilisez `--add-data` (sous Linux/mac : `src/PassParrot/resources:PassParrot/resources`).  
> Pensez au `qt.conf` / manifest DPI si nécessaire.

---

## 🧰 Astuces & bonnes pratiques

- Activez les **backups rotatifs** avant écriture (opto) pour minimiser la perte de données en cas de crash.
- Ajoutez un **file lock (QLockFile)** pour éviter d’ouvrir le même coffre dans 2 instances.
- Évitez d’afficher des détails crypto (sel/nonce/tag) dans les messages d’erreur utilisateur.
- Nettoyez le **presse-papiers** (Clipboard + Selection) après copie d’un mot de passe.

---

## ❓ FAQ

**Q. Où est stocké `ipc_token` ?**  
R. Dans le **dossier de stockage** configuré par l’app. Ouvrez **Settings → Portable / Storage → Open folder**.

**Q. L’extension ne trouve rien à remplir**  
R. Vérifiez que l’URL (domaine) correspond bien au champ `url` de vos entrées. La recherche lie simplement l’`origin` (`https://domaine`) au champ `url`.

**Q. Mot de passe incorrect ou coffre corrompu**  
R. Le format v2 lève une erreur générique si l’authentification échoue ou si l’intégrité est brisée (tag GCM invalide).

---

## 📝 Licence

MIT — faites-en bon usage, et contributions bienvenues !

---

## 👤 Crédit

**Created by N1motv** — https://github.com/n1motv

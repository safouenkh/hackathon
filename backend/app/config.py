"""Application settings, read from environment variables or the .env file."""
from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    postgres_db: str = "dalila"
    postgres_admin_user: str = "dalila_admin"
    postgres_admin_password: SecretStr = SecretStr("")
    postgres_ro_user: str = "dalila_ro"
    postgres_ro_password: SecretStr = SecretStr("")
    # Compte d'écriture : ajoute seulement les demandes envoyées et les besoins non couverts
    postgres_rw_user: str = "dalila_rw"
    postgres_rw_password: SecretStr = SecretStr("")
    # Compte de la page admin : catégories, classement, paramètres, journal (jamais les contacts des demandes)
    postgres_gestion_user: str = "dalila_gestion"
    postgres_gestion_password: SecretStr = SecretStr("")
    admin_session_heures: float = 8.0       # durée d'une session admin
    admin_cookie_securise: bool = True      # cookie « Secure » (HTTPS) ; false seulement en local sans HTTPS
    relecture_auto: bool = False           # relecture automatique des pages des organismes (phase 6)
    relecture_jours: float = 7.0           # intervalle de la relecture automatique, en jours
    afi_dump_path: str = "Chatbot Dalila/Dalila use case 1/afi.sql"
    # URL publique de base des fichiers zone_documents.fichier (inconnue au 26/11/2026 : vide = pas de lien)
    afi_documents_base_url: str = ""
    # Carte publique des lots (relevé, migration 0023) : adresse de la carte ; la copie locale sert aux essais
    carte_afi_url: str = "https://afi.e-industrie.gov.tn/"
    # Adresse publique du front (pages formulaire) ; vide = liens relatifs « /formulaire/... »
    frontend_base_url: str = ""
    # Ontologie (Turtle) : vide = ontology/afi_ontology.ttl du dépôt
    ontologie_path: str = ""
    # Dossier des fichiers de l'application (PDF, pages) : vide = stockage/ à la racine du projet
    stockage_dir: str = ""
    # Index vectoriel des passages (Qdrant) et modèle d'embedding (BGE-M3, licence MIT)
    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_collection_passages: str = "passages_documents"
    embedding_model: str = "BAAI/bge-m3"
    embedding_device: str = ""            # vide : cuda:0 si disponible, sinon cpu
    qdrant_timeout_seconds: float = 5.0
    # Banc de test LLM (scripts/banc_llm_gemini.py) : clé jamais affichée ni committée
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-flash-latest"
    gemini_fallback_models: str = ""      # modèles de repli, séparés par des virgules (surcharge 503, délai)
    llm_timeout_seconds: float = 30.0     # délai maximal par appel au LLM
    # Moteur du banc : « ollama » (modèle local, rien ne sort de la machine) ou « gemini » (comparaison)
    llm_moteur: str = "gemini"
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = ""
    ollama_num_ctx: int = 32768           # consignes + 14 outils ≈ 30 000 caractères ; Ollama coupe au-delà
    ollama_reflexion: bool = False        # raisonnement avant réponse (plus lent)
    ollama_keep_alive: str = "30m"        # modèle gardé en mémoire entre deux questions
    # Apprentissage contrôlé (migration 0020) : chaîne lancée en arrière-plan après un message ou un avis, au plus une
    # fois par période ; désactivée pendant les tests (tests/conftest.py).
    apprentissage_auto: bool = True
    # Modèle de recherche chargé au démarrage de la bulle (sinon la 1re question « avantages » attend ≈ 14 s,
    # mesure du 29/11) ; désactivé pendant les tests.
    prechauffage_recherche: bool = True
    apprentissage_periode_s: int = 300
    # Interface web du banc (/banc) : désactivée par défaut, jamais en production
    banc_llm_actif: bool = False

    # Bulle Dalila du site (/api/dalila) : origines des sites qui l'affichent (séparées par des virgules ;
    # vide = bulle désactivée), cookies, conservation (décision du 28/11 : visiteurs 30 jours), limites.
    site_origines: str = ""                    # ex. http://127.0.0.1:8002
    dalila_cookie_securise: bool = True       # cookie « Secure » (HTTPS) ; false seulement en local sans HTTPS
    promoteur_session_jours: float = 30.0
    conservation_visiteurs_jours: float = 30.0
    bulle_messages_max: int = 30              # messages par visiteur (et par adresse) sur la fenêtre ci-dessous
    bulle_fenetre_minutes: float = 10.0

    # Service « langues et voix » (Dalila_Language, rôle 4) : vide = voix désactivée, réponse écrite seule.
    langue_url: str = ""                  # ex. http://127.0.0.1:7860
    langue_timeout_seconds: float = 60.0  # synthèse et reconnaissance tournent sur processeur

    def conninfo(self, admin: bool = False) -> str:
        """libpq connection string (key=value form, values are quoted by psycopg.conninfo)."""
        from psycopg.conninfo import make_conninfo

        user = self.postgres_admin_user if admin else self.postgres_ro_user
        password = self.postgres_admin_password if admin else self.postgres_ro_password
        return make_conninfo(
            host=self.postgres_host,
            port=self.postgres_port,
            dbname=self.postgres_db,
            user=user,
            password=password.get_secret_value(),
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()

"""Configuração de conexão com o Postgres, lida do .env."""

from psycopg.conninfo import make_conninfo
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class DbSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5434
    postgres_db: str = "tracker"
    # Nome que aparece em pg_stat_activity; configurável para o core não depender do projeto.
    db_application_name: str = "topic_tracker_agent"
    postgres_user: str = "postgres"
    postgres_password: SecretStr
    ingestor_password: SecretStr
    agent_ro_password: SecretStr
    agent_rw_password: SecretStr

    def conninfo(self, role: str = "admin") -> str:
        """Conninfo para um dos roles: admin (dono do schema), ingestor_rw, agent_ro ou agent_rw (grava as decisões do agente)."""
        users = {
            "admin": (self.postgres_user, self.postgres_password),
            "ingestor_rw": ("ingestor_rw", self.ingestor_password),
            "agent_ro": ("agent_ro", self.agent_ro_password),
            "agent_rw": ("agent_rw", self.agent_rw_password),
        }
        user, password = users[role]
        return make_conninfo(
            host=self.postgres_host,
            port=self.postgres_port,
            dbname=self.postgres_db,
            user=user,
            password=password.get_secret_value(),
            application_name=self.db_application_name,
        )

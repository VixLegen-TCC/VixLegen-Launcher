-- VixLegen V8 | MySQL 8 | selecione o schema existente antes de executar.
-- Backup previo. Nao cria nem apaga o banco principal.
SET NAMES utf8mb4;

-- SQL/01_chat_historico.sql (fonte original)
-- Execute em VixLegenDB (ou no banco configurado em DB_NAME), após backup.
-- IDs dos titulares validados pelo Java; independente do tipo físico das tabelas legadas.
CREATE TABLE IF NOT EXISTS chat_ia_conversa (
    id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    usuario_id BIGINT NOT NULL,
    empresa_id BIGINT NOT NULL,
    titulo VARCHAR(120) NOT NULL DEFAULT 'Nova conversa',
    criada_em DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    atualizada_em DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    INDEX ix_chat_dono (usuario_id, empresa_id, atualizada_em)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS chat_ia_turno (
    id BIGINT NOT NULL AUTO_INCREMENT,
    conversa_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    pergunta TEXT NOT NULL,
    resposta_json LONGTEXT NOT NULL,
    em_memoria BOOLEAN NOT NULL DEFAULT TRUE,
    criada_em DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    INDEX ix_chat_turno (conversa_id, id),
    CONSTRAINT fk_chat_turno_conversa FOREIGN KEY (conversa_id)
        REFERENCES chat_ia_conversa(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- SQL/02_chat_anexo.sql (fonte original)
-- Execute no mesmo schema da V7.1. Um anexo ativo por conversa.
CREATE TABLE IF NOT EXISTS chat_ia_anexo (
  conversa_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  arquivo VARCHAR(240) NOT NULL,
  documento_json LONGTEXT NOT NULL,
  caracteres INT NOT NULL,
  trechos INT NOT NULL,
  criado_em DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (conversa_id), UNIQUE KEY uk_chat_anexo_id (id),
  CONSTRAINT fk_chat_anexo_conversa FOREIGN KEY (conversa_id)
    REFERENCES chat_ia_conversa(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- SQL/03_chat_processo.sql (fonte original)
-- Execute no schema da V7.2. Vínculo imutável; a autorização é reavaliada no Java.
-- Sem FK para processo: se for excluído, o vínculo permanece e bloqueia a leitura do histórico.
CREATE TABLE IF NOT EXISTS chat_ia_processo (
  conversa_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  processo_id BIGINT NOT NULL,
  PRIMARY KEY (conversa_id),
  CONSTRAINT fk_chat_processo_conversa FOREIGN KEY (conversa_id)
    REFERENCES chat_ia_conversa(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

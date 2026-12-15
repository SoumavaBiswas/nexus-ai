-- PostgreSQL initialization script for Nexus AI
-- Creates the separate database used by LiteLLM Proxy for virtual key management
-- while keeping application tables isolated in nexus_ai.

SELECT 'CREATE DATABASE litellm'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'litellm')\gexec

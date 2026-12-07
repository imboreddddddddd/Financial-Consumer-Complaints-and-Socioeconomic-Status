-- Create the database for this project.
-- Safe to run more than once.
--
-- This file is the human-readable version, for MySQL Workbench or the
-- mysql client. src/load_db.py does NOT run this file: it builds the same
-- statement from DB_NAME in .env (default consumer_complaints), so a test
-- database name in .env is always the one that gets created and loaded.

CREATE DATABASE IF NOT EXISTS consumer_complaints
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

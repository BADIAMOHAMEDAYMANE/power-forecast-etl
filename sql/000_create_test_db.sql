-- Exécuté par l'image Docker au premier démarrage : crée une base dédiée aux tests,
-- pour que pytest ne touche jamais aux vraies données.
CREATE DATABASE power_test;

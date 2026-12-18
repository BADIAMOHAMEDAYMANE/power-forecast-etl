{#
    Moyenne nationale d'une variable météo : moyenne des villes pondérée par leur
    population, pour une seule source. Une ville sans valeur à cette heure sort à la fois
    de la somme et du dénominateur : le résultat reste une vraie moyenne des villes
    disponibles. À utiliser dans un GROUP BY, sur une jointure avec dim_city (colonne weight).
#}
{% macro national_avg(column, source) -%}
    sum({{ column }} * weight) filter (where source = '{{ source }}' and {{ column }} is not null)
    / sum(weight) filter (where source = '{{ source }}' and {{ column }} is not null)
{%- endmacro %}

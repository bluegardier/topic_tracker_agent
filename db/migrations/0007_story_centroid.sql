-- Centroide da história (T1): soma dos vetores dos artigos, para comparar artigo novo com a história inteira e não
-- só com o líder. Medido no golden em 2026-12-26: B-cubed do bloco dev do Divinity 0,57 (líder) -> 0,89 (centroide).
-- Guarda a soma (não a média) para atualizar com uma adição por artigo; a comparação normaliza.
ALTER TABLE core.story ADD COLUMN centroid_sum vector(768);
COMMENT ON COLUMN core.story.centroid_sum IS 'Soma dos vetores dos artigos (manchete + texto quando houver); NULL nos métodos por líder.';

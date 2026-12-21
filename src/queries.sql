-- The six queries over a packet's record (table `facts`). Run one with src/query.py.
-- Every row says whether it is accepted or waiting for a person, and gives its document and page.
-- The four clinical lists hold only affirmed mentions: negated, family, historical and uncertain ones are in review_queue and page_facts.
-- In those four a record merged from several mentions is one row (docs/POLICY.md); `pages` lists every page it stands on.

-- name: abnormal_labs
SELECT f.date, json_extract(f.value, '$.name') AS test, json_extract(f.value, '$.value') AS result, json_extract(f.value, '$.unit') AS unit,
       json_extract(f.value, '$.flag') AS flag,
       CASE f.status WHEN 'accepted' THEN 'accepted' ELSE 'waiting' END AS review, f.doc_id AS document, d.type AS document_type, f.page,
       (SELECT group_concat(page, ', ') FROM (SELECT DISTINCT g.page AS page FROM facts g WHERE coalesce(g.merge_id, g.fact_id) = f.fact_id ORDER BY g.page)) AS pages
FROM facts f LEFT JOIN documents d ON d.doc_id = f.doc_id
WHERE f.kind = 'lab' AND f.context = 'affirmed' AND coalesce(json_extract(f.value, '$.flag'), '') <> '' AND (f.merge_id IS NULL OR f.merge_id = f.fact_id)
ORDER BY f.date IS NULL, f.date, test, f.page, f.span_start;

-- name: medication_list
SELECT json_extract(f.value, '$.name') AS medicine, json_extract(f.value, '$.strength') AS strength, json_extract(f.value, '$.dose_form') AS form,
       json_extract(f.value, '$.route') AS route, json_extract(f.value, '$.frequency') AS frequency,
       CASE WHEN EXISTS (SELECT 1 FROM json_each(f.marks) WHERE json_each.value = 'stopped') THEN 'stopped' ELSE 'listed' END AS state, f.date,
       CASE f.status WHEN 'accepted' THEN 'accepted' ELSE 'waiting' END AS review, f.doc_id AS document, d.type AS document_type, f.page,
       (SELECT group_concat(page, ', ') FROM (SELECT DISTINCT g.page AS page FROM facts g WHERE coalesce(g.merge_id, g.fact_id) = f.fact_id ORDER BY g.page)) AS pages
FROM facts f LEFT JOIN documents d ON d.doc_id = f.doc_id
WHERE f.kind = 'medication' AND f.context = 'affirmed' AND (f.merge_id IS NULL OR f.merge_id = f.fact_id)
ORDER BY medicine COLLATE NOCASE, f.date IS NULL, f.date, f.page, f.span_start;

-- name: conditions_icd10
SELECT json_extract(f.value, '$.name') AS condition,
       CASE WHEN f.icd10 IS NOT NULL THEN f.icd10 WHEN f.code_system = 'ICD10CM' THEN f.code END AS icd10,
       CASE WHEN f.icd10 IS NOT NULL THEN f.icd10_name WHEN f.code_system = 'ICD10CM' THEN f.code_name END AS icd10_name,
       CASE WHEN f.icd10_method LIKE 'derived%' THEN 'derived, unverified'
            WHEN f.icd10 IS NOT NULL OR f.code_system = 'ICD10CM' THEN 'exact name, suggestion' END AS how_obtained,
       f.date, CASE f.status WHEN 'accepted' THEN 'accepted' ELSE 'waiting' END AS review, f.doc_id AS document, d.type AS document_type, f.page,
       (SELECT group_concat(page, ', ') FROM (SELECT DISTINCT g.page AS page FROM facts g WHERE coalesce(g.merge_id, g.fact_id) = f.fact_id ORDER BY g.page)) AS pages
FROM facts f LEFT JOIN documents d ON d.doc_id = f.doc_id
WHERE f.kind = 'condition' AND f.context = 'affirmed' AND (f.merge_id IS NULL OR f.merge_id = f.fact_id)
ORDER BY condition COLLATE NOCASE, f.date IS NULL, f.date, f.page, f.span_start;

-- name: allergies
SELECT json_extract(f.value, '$.name') AS allergy, f.date,
       CASE f.status WHEN 'accepted' THEN 'accepted' ELSE 'waiting' END AS review, f.doc_id AS document, d.type AS document_type, f.page,
       (SELECT group_concat(page, ', ') FROM (SELECT DISTINCT g.page AS page FROM facts g WHERE coalesce(g.merge_id, g.fact_id) = f.fact_id ORDER BY g.page)) AS pages
FROM facts f LEFT JOIN documents d ON d.doc_id = f.doc_id
WHERE f.kind = 'allergy' AND f.context = 'affirmed' AND (f.merge_id IS NULL OR f.merge_id = f.fact_id)
ORDER BY allergy COLLATE NOCASE, f.page, f.span_start;

-- name: review_queue
SELECT CASE WHEN f.code IS NULL THEN f.extraction_confidence ELSE min(f.extraction_confidence, f.mapping_confidence) END AS confidence,
       f.kind, f.source_text AS printed, f.context,
       (SELECT group_concat(json_each.value, '; ') FROM json_each(f.review_reasons)) AS why,
       'waiting' AS review, f.doc_id AS document, d.type AS document_type, f.page
FROM facts f LEFT JOIN documents d ON d.doc_id = f.doc_id
WHERE f.status <> 'accepted'
ORDER BY confidence, f.page, f.span_start;

-- name: page_facts
SELECT f.kind, f.source_text AS printed, json_extract(f.value, '$.name') AS name, json_extract(f.value, '$.value') AS result,
       json_extract(f.value, '$.unit') AS unit, f.context, f.date,
       CASE f.status WHEN 'accepted' THEN 'accepted' ELSE 'waiting' END AS review, f.doc_id AS document, d.type AS document_type, f.page
FROM facts f LEFT JOIN documents d ON d.doc_id = f.doc_id
WHERE f.page = :page
ORDER BY f.span_start, f.fact_id;

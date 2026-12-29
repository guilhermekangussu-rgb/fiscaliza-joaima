INSERT INTO alertas (tipo_alerta, severidade, titulo, descricao, contrato_id, fornecedor_id)
SELECT 'ADITIVO_ACIMA_25', 'ALTA', 'Contrato com aditivo acima de 25%',
  'O contrato ' || c.numero_contrato || '/' || c.ano || ' passou de R$ ' || c.valor_inicial || ' para R$ ' || c.valor_atual || '.',
  c.id, c.fornecedor_id
FROM contratos c
WHERE c.valor_inicial > 0 AND c.valor_atual > (c.valor_inicial * 1.25)
  AND NOT EXISTS (SELECT 1 FROM alertas a WHERE a.contrato_id = c.id AND a.tipo_alerta = 'ADITIVO_ACIMA_25');

INSERT INTO alertas (tipo_alerta, severidade, titulo, descricao, empenho_id, fornecedor_id)
SELECT 'DISPENSA_ALTA', 'MEDIA', 'Compra direta acima de R$ 50 mil',
  'Empenho ' || e.numero_empenho || '/' || e.ano || ' via ' || COALESCE(e.modalidade_licitacao, 'Dispensa/Inexigibilidade') || ' no valor de R$ ' || e.valor_empenhado || '.',
  e.id, e.fornecedor_id
FROM empenhos e
WHERE (e.modalidade_licitacao ILIKE '%dispensa%' OR e.modalidade_licitacao ILIKE '%inexigibilidade%')
  AND e.valor_empenhado > 50000
  AND NOT EXISTS (SELECT 1 FROM alertas a WHERE a.empenho_id = e.id AND a.tipo_alerta = 'DISPENSA_ALTA');

-- Rodar um dia de novo substitui as falhas dele em agent.run_error (como as entregas): o agent_rw precisa de DELETE
-- só nesta tabela (a 0013 esqueceu; migration aplicada não se edita, por causa do checksum).
GRANT DELETE ON agent.run_error TO agent_rw;

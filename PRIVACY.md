# Privacy in RetroClick 0.5

Use a separate test profile. The built-in demo needs no site access. On authorized pages the extension can read visible text, links including query strings, positions, visual styles and thumbnails. Broad HTTP and HTTPS access is optional. Avoid confidential pages, messages, banking, healthcare and signed-in accounts. Filters skip many forms, sensitive fields and dialogs, but can miss private data. Private browsing is unsupported.

The extension stores settings, site exceptions and a random profile identifier locally. The Rust app holds previews and the search index in memory, shared only within a profile. The Off screen list is computed from the same records. Closing a tab keeps its records until expiry. The default window is 120 seconds. Memory pressure can shorten it. Pausing stops new capture. Clear history removes that profile’s records when connected. Revoking access requests a purge. If offline, quit the app or wait for expiry. Quitting the shared app drops records for all profiles. The OS may page memory to disk or produce crash dumps. Browser history, caches and pairing files have separate lifetimes.

There is no analytics service or remote history upload. Optional external image recovery is off by default. Enabling it allows extra HTTPS requests without credentials for eligible pictures and CSS backgrounds. The server may see your IP, page origin and image URL. Opening a recovered link makes a normal request to the destination. Always check the address first.

## Português

A lista Fora da tela usa as cenas já guardadas no perfil, inclusive as de abas fechadas. Ela não cria um segundo histórico. A demonstração usa um feed fictício incluído na extensão e não exige acesso a sites.

Esta versão é experimental. Use um perfil separado, um feed fictício e autorização individual. A opção de autorizar todos os sites amplia o acesso para páginas HTTP e HTTPS compatíveis. O conteúdo reproduzido pode incluir informações pessoais, mesmo quando o site não parece sensível.

## Dados e acesso

A extensão tenta identificar textos visíveis, coordenadas, títulos de imagens, miniaturas JPEG e endereços de links. O perfil recebe um identificador aleatório local. As configurações, exceções e o identificador ficam no armazenamento local da extensão. O programa Rust guarda as cenas temporárias em memória. A busca usa um índice local de até 16 KiB por cena, apagado junto com ela. Ele inclui o site, textos, descrições e partes dos endereços de links. A consulta não fica salva pelo RetroClick. Parâmetros e fragmentos de destinos não entram no índice como partes da URL, mas podem aparecer como texto visível ou no endereço armazenado para abrir o link. A integração usa arquivos de configuração e de conexão locais, que não devem ser enviados em relatórios de erro.

A partir da versão 0.3, a reconstrução inclui detalhes visuais de elementos próximos ao conteúdo permitido, como cores, fundos em gradiente, bordas, recortes e sombras. A extensão não usa uma captura de tela integral para isso. Miniaturas JPEG idênticas são compartilhadas no mesmo perfil até a última cena que as utiliza ser removida. Não há reutilização de miniaturas entre perfis.

O RetroClick não tem conta, serviço remoto de análise nem envio de histórico para terceiros. Abrir um link inicia uma navegação normal, que pode gerar requisições ao destino. O sistema operacional pode usar paginação e criar relatórios de falha. Não há garantia de eliminação física imediata de todos os bytes.

## Imagens externas opcionais (0.3.2)

Por padrão, a extensão usa apenas imagens já legíveis na página. Se você ativar **Recuperar imagens externas** e salvar, a opção valerá para as próximas capturas de todas as páginas HTTPS autorizadas no perfil. Para algumas imagens visíveis que o navegador não permite exportar diretamente, o RetroClick pode consultar de novo a URL HTTPS da imagem, preferindo a cópia em cache. A consulta usa CORS, omite credenciais e Referer e recusa redirecionamentos. O servidor ainda pode receber IP, origem da página (Origin) e endereço da imagem com parâmetros. Os filtros podem deixar passar identificadores. A imagem devolvida pode mudar em relação à exibida.

A extensão não envia a cena ao servidor. A miniatura entra no histórico local e a reprodução usa os dados guardados. Desmarque a opção e salve para desativar as novas consultas. Para remover cenas existentes use Apagar histórico. O cache HTTP do navegador tem retenção independente.

## Fundos e camadas (0.4.0)

A opção de imagens externas também permite consultar fundos CSS HTTPS, inclusive do próprio site, com recurso já registrado pelo navegador. A regra vale para imagens CSS com uma URL simples. As mesmas restrições de credenciais e redirecionamento se aplicam. Fotografias de fundo podem aparecer sob camadas transparentes. O arquivo original pode conter áreas recortadas no site. O filtro é aproximado.

Para evitar trabalho repetido, cada documento pode guardar temporariamente até 18 miniaturas (total de até 280 mil caracteres de dados codificados) para reutilização por até oito segundos. O descarte físico depende do navegador, que pode suspender temporizadores. A extensão limpa o cache ao processar comandos de limpeza e mudanças de modo de captura. Uma impressão digital da cena permite evitar envios idênticos ao aplicativo local. Os endereços de fundos não são salvos como estilos na cena. A reprodução usa dados locais.

## Limites da filtragem

O filtro usa regras locais. Exclui elementos de formulários, áreas editáveis comuns e regiões marcadas como privadas. Algumas telas com campos de pagamento ou senha interrompem a captura. Os filtros não identificam todo conteúdo privado, incluindo imagens com texto, mensagens, parâmetros de URL ou páginas com componentes personalizados. Não há OCR. Não conceda acesso a e-mail, prontuários, páginas bancárias, painéis de trabalho, conversas privadas ou sites onde haja segredos. A proteção não foi auditada.

Não há suporte para janelas anônimas. Ao revisar um site, a visualização sobre a página é limitada à aba e à origem atuais. Para acessar várias abas, use a interface da própria extensão. A revisão não reproduz ações do site. Verifique o destino antes de abrir um link.

## Retenção e remoção

A duração padrão é de 120 segundos. Uma aba fechada deixa de produzir registros. Fechar o navegador no modo automático permite recuperar o conteúdo até vencer o prazo. O modo estrito limpa o perfil quando seu último conector sai. A pausa impede novas capturas, mas o histórico existente continua até a expiração. Apagar pelo painel remove os registros daquele perfil. Revogar permissões faz a extensão tentar eliminar todo o histórico do perfil. Se o aplicativo estiver desconectado, a remoção pode exigir encerrar o processo ou aguardar a expiração.

Use a opção de sair pela bandeja do Windows para encerrar o processo compartilhado e descartar o histórico de todos os perfis. A atividade de outras extensões, o histórico normal do navegador e a navegação no destino não são apagados.

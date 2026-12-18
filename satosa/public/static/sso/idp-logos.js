/* Loghi dei gestori SPID serviti dal proxy: il browser del cittadino non contatta
   cdn.jsdelivr.net (logo_uri del registro AgID). File in /static/spid/idp/, da
   italia/spid-sp-access-button src/production/img/ al commit
   66b165b8b8390209cef767f9475391d3e5f3b15e, usati cosi' come sono (marchi registrati
   dei gestori, vedi LICENSE-spid-sp-access-button.md accanto ai file).
   Gestore nuovo nel registro senza file qui = tessera con il nome in testo. */
var SSO_IDP_LOGO_FILES = [
  'spid-idp-arubaid.svg', 'spid-idp-etnaid.svg', 'spid-idp-infocamereid.svg',
  'spid-idp-infocertid.svg', 'spid-idp-intesigroupspid.svg', 'spid-idp-lepidaid.svg',
  'spid-idp-namirialid.svg', 'spid-idp-posteid.svg', 'spid-idp-sielteid.svg',
  'spid-idp-spiditalia.svg', 'spid-idp-teamsystemid.svg', 'spid-idp-timid.svg'
];

/* entity_id -> file: copre anche la lista di fallback del generatore (logo_uri vuoto) */
var SSO_IDP_LOGO_BY_ENTITY = {
  'https://loginspid.aruba.it': 'spid-idp-arubaid.svg',
  'https://id.eht.eu': 'spid-idp-etnaid.svg',
  'https://loginspid.infocamere.it': 'spid-idp-infocamereid.svg',
  'https://identity.infocert.it': 'spid-idp-infocertid.svg',
  'https://idp.intesigroup.com': 'spid-idp-intesigroupspid.svg',
  'https://id.lepida.it/idp/shibboleth': 'spid-idp-lepidaid.svg',
  'https://idp.namirialtsp.com/idp': 'spid-idp-namirialid.svg',
  'https://posteid.poste.it': 'spid-idp-posteid.svg',
  'https://identity.sieltecloud.it': 'spid-idp-sielteid.svg',
  'https://identity.sielte.it': 'spid-idp-sielteid.svg',
  'https://spid.register.it': 'spid-idp-spiditalia.svg',
  'https://spid.teamsystem.com/idp': 'spid-idp-teamsystemid.svg',
  'https://login.id.tim.it/affwebservices/public/saml2sso': 'spid-idp-timid.svg'
};

/* idp = {entity_id, logo_uri} -> URL locale del logo, oppure null (nome in testo).
   Un URL esterno non viene mai restituito. */
function ssoIdpLogo(idp) {
  if (!idp) return null;
  var f = SSO_IDP_LOGO_BY_ENTITY[idp.entity_id];
  var uri = idp.logo_uri || '';
  if (!f && uri) {
    var base = uri.split(/[?#]/)[0].split('/').pop();
    if (SSO_IDP_LOGO_FILES.indexOf(base) >= 0) f = base;
  }
  if (f) return '/static/spid/idp/' + f;
  if (uri.indexOf('/static/') === 0) return uri;
  return null;
}

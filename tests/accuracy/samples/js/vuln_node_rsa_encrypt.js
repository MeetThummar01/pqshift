const crypto = require("crypto");

function encryptCard(publicKeyPem, buf) {
  return crypto.publicEncrypt({ key: publicKeyPem, padding: crypto.constants.RSA_PKCS1_OAEP_PADDING }, buf);
}
module.exports = { encryptCard };

const crypto = require("crypto");

function legacyVerify(publicKeyPem, payload, signature) {
  const verifier = crypto.createVerify("SHA256");
  verifier.update(payload);
  return verifier.verify(publicKeyPem, signature, "base64");
}
module.exports = { legacyVerify };

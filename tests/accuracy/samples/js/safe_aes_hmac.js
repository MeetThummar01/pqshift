const crypto = require("crypto");

function sealAndMac(key, macKey, plaintext) {
  const iv = crypto.randomBytes(12);
  const cipher = crypto.createCipheriv("aes-256-gcm", key, iv);
  const out = Buffer.concat([cipher.update(plaintext), cipher.final()]);
  const tag = crypto.createHmac("sha256", macKey).update(out).digest("hex");
  return { iv, out, tag };
}
module.exports = { sealAndMac };

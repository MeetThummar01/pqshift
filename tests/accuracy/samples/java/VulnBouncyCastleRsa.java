import org.bouncycastle.crypto.encodings.OAEPEncoding;
import org.bouncycastle.crypto.engines.RSAEngine;

public class VulnBouncyCastleRsa {
    public OAEPEncoding wrapper() {
        return new OAEPEncoding(new RSAEngine());
    }
}

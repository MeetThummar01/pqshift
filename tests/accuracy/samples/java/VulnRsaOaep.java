import javax.crypto.Cipher;
import java.security.PublicKey;

public class VulnRsaOaep {
    public byte[] encrypt(PublicKey key, byte[] data) throws Exception {
        Cipher cipher = Cipher.getInstance("RSA/ECB/OAEPWithSHA-256AndMGF1Padding");
        cipher.init(Cipher.ENCRYPT_MODE, key);
        return cipher.doFinal(data);
    }
}

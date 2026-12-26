import java.security.KeyPairGenerator;

public class AuthTest {
    public void testKeys() throws Exception {
        KeyPairGenerator gen = KeyPairGenerator.getInstance("RSA");
        gen.initialize(2048);
        gen.generateKeyPair();
    }
}

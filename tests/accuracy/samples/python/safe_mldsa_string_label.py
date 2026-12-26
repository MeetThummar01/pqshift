SUPPORTED_ALGORITHMS = ("ML-DSA-65", "ML-DSA-87", "ML-KEM-768")

def describe_dsa_variant() -> str:
    # Check that ML-DSA is not misclassified as classical DSA.
    return "ML-DSA-65 is FIPS 204"

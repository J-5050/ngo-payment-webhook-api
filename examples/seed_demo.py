from app.database import SessionLocal
from app.models import Donor, Payment, PaymentStatus


def main() -> None:
    with SessionLocal() as db:
        if db.get(Payment, "pay_demo_1001") is not None:
            print("Demo payment already exists: pay_demo_1001")
            return
        donor = Donor(name="Demo Donor", email="demo.donor@example.org")
        db.add(donor)
        db.flush()
        db.add(Payment(
            id="pay_demo_1001",
            donor_id=donor.id,
            amount_paise=125000,
            currency="INR",
            status=PaymentStatus.PENDING,
            description="Rural education donation",
        ))
        db.commit()
    print("Created pay_demo_1001 for ₹1,250.00 (PENDING)")


if __name__ == "__main__":
    main()
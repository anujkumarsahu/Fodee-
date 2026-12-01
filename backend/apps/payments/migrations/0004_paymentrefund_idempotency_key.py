from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("payments", "0003_paymenttransaction_one_live_payment_per_bill"),
    ]

    operations = [
        migrations.AddField(
            model_name="paymentrefund",
            name="idempotency_key",
            field=models.CharField(blank=True, max_length=128, null=True),
        ),
        migrations.AddConstraint(
            model_name="paymentrefund",
            constraint=models.UniqueConstraint(
                fields=("payment", "idempotency_key"),
                name="uniq_refund_idempotency_key_per_payment",
            ),
        ),
    ]

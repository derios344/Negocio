from decimal import Decimal
from django import forms
from .models import (
    AjusteStock, Cliente, ItemVenta, Movimiento, PagoFiado, Producto, Reposicion, Venta,
)


class ProductoForm(forms.ModelForm):
    class Meta:
        model = Producto
        fields = ["nombre", "codigo", "precio", "stock", "stock_minimo"]
        widgets = {
            "nombre": forms.TextInput(attrs={"class": "form-control"}),
            "codigo": forms.TextInput(attrs={"class": "form-control"}),
            "precio": forms.NumberInput(attrs={"class": "form-control", "min": "0.01", "step": "0.01"}),
            "stock": forms.NumberInput(attrs={"class": "form-control", "min": "0", "step": "0.01"}),
            "stock_minimo": forms.NumberInput(attrs={"class": "form-control", "min": "0", "step": "0.01"}),
        }

    def clean_codigo(self):
        return self.cleaned_data["codigo"] or None


class EditarProductoForm(forms.ModelForm):
    class Meta:
        model = Producto
        fields = ["nombre", "codigo", "precio", "stock_minimo", "activo"]
        widgets = {
            "nombre": forms.TextInput(attrs={"class": "form-control"}),
            "codigo": forms.TextInput(attrs={"class": "form-control"}),
            "precio": forms.NumberInput(attrs={"class": "form-control", "min": "0.01", "step": "0.01"}),
            "stock_minimo": forms.NumberInput(attrs={"class": "form-control", "min": "0", "step": "0.01"}),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def clean_codigo(self):
        return self.cleaned_data["codigo"] or None


class ClienteForm(forms.ModelForm):
    class Meta:
        model = Cliente
        fields = ["nombre", "telefono", "email"]
        widgets = {
            "nombre": forms.TextInput(attrs={"class": "form-control"}),
            "telefono": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
        }


class AjusteStockForm(forms.ModelForm):
    operacion = forms.ChoiceField(
        label="Operación",
        choices=(("AGREGAR", "Agregar stock"), ("QUITAR", "Quitar stock")),
        initial="AGREGAR",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    cantidad = forms.DecimalField(
        label="Cantidad",
        min_value=Decimal("0.01"),
        decimal_places=2,
        max_digits=10,
        help_text="Ingresá la cantidad como un número positivo.",
        widget=forms.NumberInput(attrs={
            "class": "form-control", "min": "0.01", "step": "0.01",
        }),
    )

    class Meta:
        model = AjusteStock
        fields = ["producto", "cantidad", "motivo"]
        widgets = {
            "producto": forms.Select(attrs={"class": "form-select"}),
            "motivo": forms.TextInput(attrs={"class": "form-control", "maxlength": "180"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["producto"].queryset = Producto.objects.filter(activo=True)


class ReposicionForm(forms.ModelForm):
    class Meta:
        model = Reposicion
        fields = [
            "producto_origen", "cantidad_utilizada",
            "producto_destino", "cantidad_producida",
            "producto_destino_2", "cantidad_producida_2",
        ]
        widgets = {
            "producto_origen": forms.Select(attrs={"class": "form-select"}),
            "cantidad_utilizada": forms.NumberInput(attrs={
                "class": "form-control", "min": "0.01", "step": "0.01",
            }),
            "producto_destino": forms.Select(attrs={"class": "form-select"}),
            "cantidad_producida": forms.NumberInput(attrs={
                "class": "form-control", "min": "0.01", "step": "0.01",
            }),
            "producto_destino_2": forms.Select(attrs={"class": "form-select"}),
            "cantidad_producida_2": forms.NumberInput(attrs={
                "class": "form-control", "min": "0.01", "step": "0.01",
            }),
        }
        labels = {
            "producto_origen": "Producto que se utiliza",
            "cantidad_utilizada": "Cantidad utilizada",
            "producto_destino": "Producto que se produce",
            "cantidad_producida": "Cantidad producida",
            "producto_destino_2": "Segundo producto que se produce (opcional)",
            "cantidad_producida_2": "Cantidad del segundo producto",
        }
        help_texts = {
            "producto_destino_2": "Podés producir como máximo dos productos distintos con esta reposición.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        productos = Producto.objects.filter(activo=True).order_by("nombre")
        self.fields["producto_origen"].queryset = productos
        self.fields["producto_destino"].queryset = productos
        self.fields["producto_destino_2"].queryset = productos
        self.fields["cantidad_producida_2"].required = False
        for nombre in ("producto_origen", "producto_destino", "producto_destino_2"):
            self.fields[nombre].label_from_instance = (
                lambda producto: (
                    f"{producto.nombre} · código {producto.codigo or '—'} · stock {producto.stock}"
                )
            )

    def clean(self):
        cleaned_data = super().clean()
        origen = cleaned_data.get("producto_origen")
        destino = cleaned_data.get("producto_destino")
        destino_2 = cleaned_data.get("producto_destino_2")
        cantidad_2 = cleaned_data.get("cantidad_producida_2")
        if origen and destino and origen.pk == destino.pk:
            self.add_error("producto_destino", "Elegí un producto distinto al que se utiliza.")
        if destino_2 and cantidad_2 is None:
            self.add_error("cantidad_producida_2", "Indicá cuánto se produce del segundo producto.")
        elif cantidad_2 is not None and not destino_2:
            self.add_error("producto_destino_2", "Elegí el segundo producto que se produce.")
        if destino_2 and origen and destino_2.pk == origen.pk:
            self.add_error("producto_destino_2", "El segundo producto debe ser distinto al producto utilizado.")
        if destino_2 and destino and destino_2.pk == destino.pk:
            self.add_error("producto_destino_2", "Elegí un segundo producto distinto al primero.")
        return cleaned_data


class VentaForm(forms.ModelForm):
    saldo_fiado = forms.DecimalField(
        label="¿Cuánto queda debiendo?",
        required=False,
        min_value=Decimal("0.00"),
        decimal_places=2,
        max_digits=12,
        widget=forms.NumberInput(attrs={
            "class": "form-control", "min": "0", "step": "0.01",
            "placeholder": "Si lo dejás vacío, queda debiendo el total",
        }),
    )
    metodo_abono = forms.ChoiceField(
        label="Medio de pago del abono",
        choices=PagoFiado.Metodo.choices,
        initial=PagoFiado.Metodo.EFECTIVO,
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    class Meta:
        model = Venta
        fields = ["cliente", "metodo"]
        widgets = {
            "cliente": forms.Select(attrs={"class": "form-select"}),
            "metodo": forms.Select(attrs={"class": "form-select"}),
        }
        labels = {"cliente": "Cliente (opcional)", "metodo": "Medio de pago"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["cliente"].empty_label = "Venta sin cliente"
        self.fields["cliente"].queryset = Cliente.objects.order_by("nombre")

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("metodo") == Venta.Metodo.FIADO:
            if not cleaned_data.get("cliente"):
                self.add_error("cliente", "Para registrar una venta fiada tenés que elegir un cliente.")
        elif cleaned_data.get("saldo_fiado") is not None:
            self.add_error("saldo_fiado", "Este importe solo se completa en una venta fiada.")
        return cleaned_data


class PagoFiadoForm(forms.ModelForm):
    class Meta:
        model = PagoFiado
        fields = ["importe", "metodo"]
        widgets = {
            "importe": forms.NumberInput(attrs={"class": "form-control", "min": "0.01", "step": "0.01"}),
            "metodo": forms.Select(attrs={"class": "form-select"}),
        }


class ItemVentaForm(forms.ModelForm):
    class Meta:
        model = ItemVenta
        fields = ["producto", "cantidad"]
        widgets = {
            "producto": forms.Select(attrs={"class": "form-select"}),
            "cantidad": forms.NumberInput(attrs={"class": "form-control", "min": "0.01", "step": "0.01"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["producto"].queryset = Producto.objects.filter(activo=True).order_by("nombre")
        self.fields["producto"].label_from_instance = (
            lambda producto: f"{producto.nombre} · ${producto.precio:.2f} · stock {producto.stock}"
        )


class MovimientoForm(forms.ModelForm):
    class Meta:
        model = Movimiento
        fields = ["tipo", "importe", "metodo", "descripcion"]
        widgets = {
            "tipo": forms.Select(attrs={"class": "form-select"}),
            "importe": forms.NumberInput(attrs={
                "class": "form-control form-control-lg", "min": "0.01",
                "step": "0.01", "placeholder": "Ej. 15000", "inputmode": "decimal"
            }),
            "metodo": forms.Select(attrs={"class": "form-select"}),
            "descripcion": forms.TextInput(attrs={
                "class": "form-control", "placeholder": "Ej. Venta de mercadería (opcional)",
                "maxlength": "180"
            }),
        }

    def clean_importe(self):
        importe = self.cleaned_data["importe"]
        if importe <= Decimal("0"):
            raise forms.ValidationError("El importe debe ser mayor que cero.")
        return importe


class AnularMovimientoForm(forms.Form):
    motivo = forms.CharField(
        label="Motivo de la anulación", max_length=180,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "¿Por qué se anula?"})
    )


class CierreCajaForm(forms.Form):
    efectivo_real = forms.DecimalField(
        label="Efectivo contado ($)",
        min_value=Decimal("0.00"),
        max_digits=12,
        decimal_places=2,
    )

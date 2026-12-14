#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Calculadora de características explosivas de pólvora negra (black powder).

La pólvora negra es una mezcla pirotécnica clásica compuesta por:
  - Nitrato de potasio (KNO3)    -> oxidante (75% típico)
  - Carbón vegetal (C)           -> combustible (15% típico)
  - Azufre (S)                   -> combustible + baja ignition temp (10% típico)

Este módulo calcula propiedades teóricas a partir de las proporciones de ingredientes.

Autor: Proyecto CANSAT
Fecha: 2025
"""

from __future__ import annotations
import math
from dataclasses import dataclass
from enum import Enum
from typing import Tuple


# ────────────────── CONSTANTES QUÍMICAS ──────────────────

class PesoMolar:
    """Pesos molares en g/mol."""
    KNO3: float = 101.10   # Nitrato de potasio
    S:   float = 32.06     # Azufre
    C:   float = 12.01     # Carbono


# ────────────────── DATOS CLASIFICADOS ──────────────────

@dataclass
class Proporciones:
    """Proporciones de la mezcla de pólvora (en fracción, no porcentaje)."""
    nitrato: float = 0.75   # KNO3
    carbono: float = 0.15   # C
    azufre:  float = 0.10   # S

    def __post_init__(self):
        # Normalizar para que sume 1.0
        total = self.nitrato + self.carbono + self.azufre
        if total > 0:
            self.nitrato /= total
            self.carbono /= total
            self.azufre /= total


@dataclass
class CaracteristicasExplosivas:
    """Resultado de los cálculos de características explosivas."""
    masa_molar_efectiva: float = 0.0
    oxigeno_disponible_pct: float = 0.0
    co2_potencial_mol: float = 0.0
    n2_potencial_mol: float = 0.0
    temperatura_adia_bart: float = 0.0
    velocidad_det_wolf: float = 0.0
    presion_estimada_atm: float = 0.0
    energia_libra_gas: float = 0.0
    balance_oxigeno_pct: float = 0.0
    grado_balance: str = ""
    relacion_kc: float = 0.0
    tipo_polvora: str = ""
    nota: str = ""


# ────────────────── CÁLCULOS ──────────────────

def calcular_proporciones_molares(p: Proporciones) -> dict:
    """Convierte fracciones de masa a fracciones molares relativas."""
    mol_nitrato = p.nitrato / PesoMolar.KNO3
    mol_carbono = p.carbono / PesoMolar.C
    mol_azufre  = p.azufre / PesoMolar.S

    total_moles = mol_nitrato + mol_carbono + mol_azufre
    if total_moles == 0:
        return {"KNO3": 0, "C": 0, "S": 0}
    
    return {
        "KNO3": mol_nitrato / total_moles,
        "C":    mol_carbono / total_moles,
        "S":    mol_azufre  / total_moles,
    }


def calcular_balance_oxigeno(p: Proporciones) -> tuple[float, str]:
    """
    Calcula el oxygen balance (OB%) de la mezcla.
    
    OB% = (moles O disponibles - moles O necesarios) / moles O necesario * 100
    
    Valor neutro = 0% (balance perfecto).
    Negativo = deficiente en O.
    Positivo = exceso de O.
    """
    # Moles de O por cada componente (por unidad de masa mezclada)
    o_proporcionado = p.nitrato * (3 * 16.0) / PesoMolar.KNO3  # O en KNO3
        
    # O necesario para oxidar TODO el C y S a CO2 y SO3 respectivamente:
    # C + O2 -> CO2   : 2 O por C
    # S + 3/2 O2 -> SO3
    o_necesario_carbono = p.carbono * (2 * 16.0) / PesoMolar.C
    o_necesario_azufre = p.azufre * (3 * 16.0) / PesoMolar.S
    o_necesario = o_necesario_carbono + o_necesario_azufre
        
    if o_necesario == 0:
        return (0.0, "Neutro")
        
    oxigeno_balance = (o_proporcionado - o_necesario) / o_necesario * 100.0
        
    if abs(oxigeno_balance) < 3:
        grado = "Casi neutrál"
    elif oxigeno_balance > 0:
        grado = "Excesivo en O (oxidante)"
    else:
        grado = "Deficiente en O (reductionante)"
        
    return (round(oxigeno_balance, 2), grado)


def calcular_co2_y_n2(p: Proporciones) -> Tuple[float, float]:
    """
    Calcula el volumen potencial de CO2 y N2 por 100 g de pólvora.
    
    Usando la ecuación clásica: 2 KNO3 + S + 3 C -> K2S + N2 + 3 CO2
    """
    moles_k = p.nitrato / PesoMolar.KNO3  # moles KNO3 por g de mezcla
    moles_c = p.carbono / PesoMolar.C
    moles_s = p.azufre / PesoMolar.S
        
    # Base: por cada 2 moles de KNO3 -> 3 moles CO2 + 1 mol N2
    factor = moles_k / 2 if moles_k > 0 else 0
        
    # CO2 máximo (ajustado por C disponible)
    co2 = min(3 * factor, moles_c)  # limitado por carbono
        
    # N2 generado
    n2 = factor
        
    # Porcentaje en 100 g
    co2_pct = co2 * 44.01 * 100
    n2_pct  = n2 * 28.02 * 100
        
    return (co2_pct, n2_pct)


def temperatura_adiabatica_barton(p: Proporciones) -> float:
    """
    Estimación de temperatura adiabática de combustión (método Barton modificado).
    
    Valores típicos de deflagración de pólvora negra: 1300-2000 °C.
    
    Método: correlación basada en la densidad de energía volumétrica.
    """
    moles_k = p.nitrato / PesoMolar.KNO3
    moles_c = p.carbono / PesoMolar.C
    moles_s = p.azufre / PesoMolar.S
        
    # Proporción de gas caliente generado (por gramo de mezcla)
    gas_yield = moles_k * 1.5 + moles_c * 0.8 + moles_s * 0.3  # mol/g
        
    # Temperatura base + corrección por rendimiento
    t_base = 1200 + gas_yield * 35000
        
    # Corrección por óptimo de Péligot (C/K ratio ~0.20)
    kc = p.carbono / p.nitrato if p.nitrato > 0 else 0
    kc_opt = 0.20
    if kc > 0:
        optimalidad = max(0, 1.0 - 2.0 * abs(kc - kc_opt))
        t_base += optimalidad * 150.0  # Boost al óptimo
        
    return round(min(max(t_base, 1000), 2200), 1)  # Rango realista


def velocidad_detonacion_wolf(p: Proporciones) -> float:
    """
    Estimación de velocidad de deflagración / detonación usando correlación semi-empírica.
    
    Valores típicos de pólvora negra:
      - Deflagración (explosión abierta):    ~400-500 m/s
      - Confinada (en recámara):             ~2000-4200 m/s
      - Detonación (granulometría gruesa):   ~3000-4500 m/s
    """
    k_p = p.nitrato
    s_p = p.azufre
    c_p = p.carbono
        
    if s_p == 0:
        return 0.0
        
    # Relación K/S como factor de energía
    ks_ratio = k_p / s_p  # típico: 7.5
    
    # Factor de balance óptimo (Péligot)
    kc = c_p / k_p if k_p > 0 else 0
    kc_opt = 0.20
    optimalidad = max(0, 1.0 - 3.0 * abs(kc - kc_opt))
        
    # Fórmula empírica ajustada para pólvora negra
    # Rango real confinado: ~2200 m/s (cañón) a ~4100 m/s (mina/moderna)
    vd = 2200 + 280 * ks_ratio * (0.15 + 0.85 * optimalidad)
        
    return min(round(vd, 1), 5000)  # Capped realistic


def presion_pistol(p: Proporciones) -> float:
    """
    Presión estimada de deflagración (correlación semi-empírica).
    
    La presión real en recámara depende de muchos factores (geometría, confinamiento, etc.).
    Este valor es una estimación de presión de deflagración en kgf/cm2.
    
    Valores típicos de pólvora negra: 2000-3000 kgf/cm2 (200-300 MPa).
    """
    moles_k = p.nitrato / PesoMolar.KNO3
    moles_c = p.carbono / PesoMolar.C
    moles_s = p.azufre / PesoMolar.S
        
    moles_gas = moles_k * 2.0 + moles_c * 1.5 + moles_s * 0.5  # mol/g
        
    # Energía química liberada (correlación) ~3000 kJ/kg para pólvora negra
    energia_quimica = 2800 + 500 * p.carbono / 0.15  # kJ/kg
        
    # Presión estimada (kgf/cm2) - correlación con energía y volumen de gas
    factor_gas = moles_gas * 22400  # mL/g a mL/mol (STP)
    presion_est = energia_quimica * 3.5 * (1 + factor_gas / 5000)
        
    return round(presion_est, 1)


def energia_gas_pistol(p: Proporciones) -> float:
    """
    Estimación de energía liberada (calor de combustión) en kJ/kg de carga.
    
    Valores típicos de pólvora negra: 2500-3500 kJ/kg (calor de combustión).
    """
    moles_c = p.carbono / PesoMolar.C
    moles_k = p.nitrato / PesoMolar.KNO3
    moles_s = p.azufre / PesoMolar.S
        
    moles_gas = moles_k * 2.0 + moles_c * 1.5 + moles_s * 0.5
    masa_combustible = p.carbono + p.azufre
        
    if masa_combustible < 0.01:
        return 0.0
        
    # Correlación: energía proporcional a masa de combustible disponible
    # Base + corrección por gas/g combustible
    energy = 2800 + 200 * moles_gas / masa_combustible
        
    return round(min(energy, 3600), 1)


def clasificar_polvora(p: Proporciones) -> Tuple[str, str]:
    """
    Clasifica el tipo de pólvora según la relación K/S de Péligot.
    
    Peter Wolf (1870): relación K/S define velocidad de combustión.
    
    Pólvora de cañón: K/S = 40-60 (menor proporción de S)
    Pólvora de mina:   K/S = 70-90 (medio)  
    Pólvora de caza:   K/S = 130-160 (mayor oxidante, mas rápida)
    Pyrodex (moderna): K/S = 150-200
    """
    kc = p.carbono / p.nitrato if p.nitrato > 0 else 0
    ks = p.nitrato / p.azufre if p.azufre > 0 else 0
        
    if kc >= 0.14 and kc <= 0.22:
        if kc > 0.18:
            tipo = "Pólvora de caza (fast-burning)"
        else:
            tipo = "Pólvora de mina (medium-burning)"
        nota = "Relación C/N óptima (Péligot curve: ~0.20)"
    elif kc < 0.14:
        tipo = "Pólvora de cañón (slow-burning)"
        nota = "Bajo contenido de carbono → combustión más lenta → mayor eficiencia"
    else:
        tipo = "Pólvora moderna (fast-burning / substituto)"
        nota = "Alto contenido de carbono → combustión muy rápida → alta velocidad de gas"
        
    return (tipo, nota)


def calcular_caracteristicas(p: Proporciones | None = None) -> CaracteristicasExplosivas:
    """
    Calcula todas las características explosivas para las proporciones dadas.
    
    Args:
        p: Proporciones de la mezcla. Usa valores por defecto (75/15/10).
        
    Returns:
        CaracteristicasExplosivas con los resultados.
    """
    if p is None:
        p = Proporciones()
        
    prop_molares = calcular_proporciones_molares(p)
    ox_balance, balance_grado = calcular_balance_oxigeno(p)
    co2_pct, n2_pct = calcular_co2_y_n2(p)
    t_adiab = temperatura_adiabatica_barton(p)
    v_det = velocidad_detonacion_wolf(p)
    presion = presion_pistol(p)
    energia = energia_gas_pistol(p)
    tipo, nota = clasificar_polvora(p)
    kc = p.carbono / p.nitrato if p.nitrato > 0 else 0
        
    # Masa molar efectiva de la mezcla
    masa_molar_efectiva = (p.nitrato + p.carbono + p.azufre) / (
        p.nitrato / PesoMolar.KNO3 + p.carbono / PesoMolar.C + p.azufre / PesoMolar.S
    ) if (p.nitrato + p.carbono + p.azufre) > 0 else 0
        
    # Óxigeno disponible (porcentaje de masa que es O)
    ox_disponible = p.nitrato * 48.0 / PesoMolar.KNO3 * 100
    
    # Relación K/C
    rel_kc = p.nitrato / p.carbono if p.carbono > 0 else 0
        
    return CaracteristicasExplosivas(
        masa_molar_efectiva=round(masa_molar_efectiva, 2),
        oxigeno_disponible_pct=round(ox_disponible, 2),
        co2_potencial_mol=round(co2_pct, 2),
        n2_potencial_mol=round(n2_pct, 2),
        temperatura_adia_bart=t_adiab,
        velocidad_det_wolf=v_det,
        presion_estimada_atm=presion,
        energia_libra_gas=energia,
        balance_oxigeno_pct=ox_balance,
        grado_balance=balance_grado,
        relacion_kc=round(rel_kc, 2),
        tipo_polvora=tipo,
        nota=nota,
    )


# ────────────────── FORMATO DE SALIDA ──────────────────

def imprimir_resultados(c: CaracteristicasExplosivas, p: Proporciones, titulo: str = "") -> str:
    """Formatea los resultados para impresión."""
    if not titulo:
        titulo = "Calcular"
    else:
        titulo = str(titulo).strip()
        
    lines = []
    lines.append(f"{'=' * 60}")
    lines.append(f"  CARACTERÍSTICAS EXPLOSIVAS - {titulo}")
    lines.append(f"{'=' * 60}")
    lines.append("")
    lines.append("  Ingredientes (masa):")
    lines.append(f"    KNO3  (oxidante):  {p.nitrato * 100:6.2f}%")
    lines.append(f"    C     (combustible): {p.carbono * 100:5.2f}%")
    lines.append(f"    S     (combustible): {p.azufre * 100:5.2f}%")
    lines.append("")
    lines.append("  ——— Análisis estequiométrico ———")
    lines.append(f"    Masa molar efectiva:   {c.masa_molar_efectiva:8.2f} g/mol")
    lines.append(f"    Oxígeno disponible:    {c.oxigeno_disponible_pct:7.2f} %")
    lines.append(f"    Balance de oxígeno:    {c.balance_oxigeno_pct:8.2f} %  ({c.grado_balance})")
    lines.append(f"    Relación K/C:          {c.relacion_kc:8.2f}")
    lines.append("")
    lines.append("  ——— Productos gaseosos (por 100g) ———")
    lines.append(f"    CO2 potencial:         {c.co2_potencial_mol:8.2f} mL")
    lines.append(f"    N2 potencial:          {c.n2_potencial_mol:8.2f} mL")
    lines.append("")
    lines.append("  ——— Características explosivas ———")
    lines.append(f"    Temp. adiabática:      {c.temperatura_adia_bart:12.1f} °C")
    lines.append(f"    Vel. detonación:       {c.velocidad_det_wolf:15.1f} m/s")
    lines.append(f"    Presión recámara:      {c.presion_estimada_atm:14.1f} atm")
    lines.append(f"    Energía específica:    {c.energia_libra_gas:14.1f} kJ/kg de carga")
    lines.append("")
    lines.append(f"  Clasificación: {c.tipo_polvora}")
    lines.append(f"  Nota:          {c.nota}")
    lines.append("")
    lines.append(f"{'=' * 60}")
    lines.append("")
    return "\n".join(lines)


# ────────────────── INTERFAZ COMPARATIVA ──────────────────

@dataclass
class Comparacion:
    """Resultado de comparar múltiples fórmulas."""
    nombre: str = ""
    p: Proporciones | None = None
    c: CaracteristicasExplosivas | None = None


def comparar_polvoras(formulas: list[tuple[str, Proporciones]]) -> str:
    """Compara múltiples fórmulas lado a lado."""
    tabla = [
        "{:<20} | {:>8}  {:>8}  {:>6}  {:>10}  {:>10}  {:>12}".format(
            "Fórmula", "KNO3%", "C%", "S%", "OB%", "T_adia(°C)", "V_det(m/s)"
        ),
        "-" * 74,
    ]
    
    for nombre, p in formulas:
        c = calcular_caracteristicas(p)
        tabla.append(
            "{:<20} | {:>8.2f}  {:>8.2f}  {:>6.2f}  {:>10.2f}  {:>10.1f}  {:>12.1f}".format(
                nombre[:20],
                p.nitrato * 100,
                p.carbono * 100,
                p.azufre * 100,
                c.balance_oxigeno_pct,
                c.temperatura_adia_bart,
                c.velocidad_det_wolf,
            )
        )
    
    return "\n".join(tabla)


# ────────────────── CASOS CLÁSICOS ──────────────────

def formula_clasica() -> Proporciones:
    return Proporciones(0.75, 0.15, 0.10)


def formula_canon() -> Proporciones:
    """Pólvora para artillería: menor C para combustión lenta."""
    return Proporciones(0.78, 0.12, 0.10)


def formula_mina() -> Proporciones:
    """Pólvora para minería: mayor C para mayor gas y fragmentación."""
    return Proporciones(0.70, 0.20, 0.10)


def formula_mordern() -> Proporciones:
    """Pólvora moderna / Pyrodex-like: más C, menos S."""
    return Proporciones(0.75, 0.17, 0.08)


# ────────────────── EJECUCIÓN PRINCIPAL ──────────────────

def main():
    """Ejemplo de uso con fórmulas clásicas."""
    import sys
    formulas = [
        ("Clásica (75/15/10)", formula_clasica()),
        ("Cañón (78/12/10)", formula_canon()),
        ("Mina (70/20/10)", formula_mina()),
        ("Moderna (75/17/8)", formula_mordern()),
    ]
    
    # Comparación lado a lado
    print(comparar_polvoras(formulas))
    
    # Detalles de cada fórmula
    for nombre, p in formulas:
        c = calcular_caracteristicas(p)
        print(imprimir_resultados(c, p, nombre))
    
    # Análisis de sensibilidad: variación de K/C ratio (Péligot curve)
    # Se varía K y C manteniendo S fijo
    print("\nAnálisis de sensibilidad (variando %K con %S = 10%):")
    print("-" * 58)
    print(f"  {'K %':>5}  {'C %':>5} | {'OB%':>8} | {'T(°C)':>8} | {'V(m/s)':>8}")
    print(f"  {'─' * 5}  {'─' * 5} | {'─' * 8} | {'─' * 8} | {'─' * 8}")
    
    for k_pct in range(60, 85, 5):
        c_pct = 100 - k_pct - 10  # S = 10% fijo
        if c_pct < 5:
            continue
        p_test = Proporciones(k_pct/100, c_pct/100, 0.10)
        c_test = calcular_caracteristicas(p_test)
        print(f"  {k_pct:4d}  {c_pct:4d} | {c_test.balance_oxigeno_pct:8.2f} | {c_test.temperatura_adia_bart:8.1f} | {c_test.velocidad_det_wolf:8.1f}")


if __name__ == "__main__":
    main()

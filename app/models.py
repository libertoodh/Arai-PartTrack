"""Model database sesuai ERD PRD + kolom pendukung ETA dan notifikasi."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.utils import utcnow

ROLES = ("admin", "dealer")
SOURCES = ("Gudang Distributor", "Pabrik Jepang")
CATEGORIES = ("Visor", "Cheek Pad", "Interior Liner", "Mekanisme Visor")
STATUSES = ("Diterima", "Diproses", "Dikirim", "Tiba", "Dibatalkan")
ACTIVE_STATUSES = ("Diterima", "Diproses", "Dikirim")
COMPLETED_STATUS = "Tiba"
CANCELLED_STATUS = "Dibatalkan"


class Dealer(Base):
    __tablename__ = "dealers"

    id: Mapped[int] = mapped_column(primary_key=True)
    nama: Mapped[str] = mapped_column(String(120), nullable=False)
    negara: Mapped[str] = mapped_column(String(80), nullable=False, default="Indonesia")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    users: Mapped[list["User"]] = relationship(back_populates="dealer", cascade="all, delete-orphan")
    orders: Mapped[list["Order"]] = relationship(back_populates="dealer", cascade="all, delete-orphan")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    dealer_id: Mapped[int | None] = mapped_column(ForeignKey("dealers.id"), nullable=True, index=True)
    nama: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str] = mapped_column(String(160), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="dealer")
    aktif: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    dealer: Mapped[Dealer | None] = relationship(back_populates="users")
    notifications: Mapped[list["Notification"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    status_logs: Mapped[list["StatusLog"]] = relationship(back_populates="user")


class Part(Base):
    __tablename__ = "parts"
    __table_args__ = (UniqueConstraint("nama", "kategori", "model_helm", name="uq_part_identity"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    nama: Mapped[str] = mapped_column(String(140), nullable=False, index=True)
    kategori: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    model_helm: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    stok_distributor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sumber_pasokan: Mapped[str] = mapped_column(String(40), nullable=False, default="Gudang Distributor")
    deskripsi: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    order_items: Mapped[list["OrderItem"]] = relationship(back_populates="part")


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    dealer_id: Mapped[int] = mapped_column(ForeignKey("dealers.id"), nullable=False, index=True)
    kode_lacak: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="Diterima", index=True)
    nama_pelanggan: Mapped[str | None] = mapped_column(String(60), nullable=True)

    tgl_pesan: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False, index=True)
    tgl_tiba: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    eta_hari: Mapped[int] = mapped_column(Integer, nullable=False)
    eta_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    eta_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    eta_tanggal: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    eta_metode: Mapped[str] = mapped_column(String(60), nullable=False, default="Random Forest")
    eta_diperbarui: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Snapshot kondisi saat ETA dihitung (agar dapat diaudit & dievaluasi).
    sumber_pasokan: Mapped[str] = mapped_column(String(40), nullable=False, default="Gudang Distributor")
    is_backorder: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    stok_saat_pesan: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    antrean_saat_pesan: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    bulan_pesan: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    dealer: Mapped[Dealer] = relationship(back_populates="orders")
    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order",
        cascade="all, delete-orphan",
        order_by="OrderItem.id",
    )
    status_logs: Mapped[list["StatusLog"]] = relationship(
        back_populates="order",
        cascade="all, delete-orphan",
        order_by="StatusLog.waktu, StatusLog.id",
    )
    notifications: Mapped[list["Notification"]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )

    @property
    def item_utama(self) -> "OrderItem | None":
        return self.items[0] if self.items else None

    @property
    def part(self) -> "Part | None":
        item = self.item_utama
        return item.part if item else None

    @property
    def qty_total(self) -> int:
        return sum(item.qty for item in self.items)

    @property
    def last_log(self) -> "StatusLog | None":
        return self.status_logs[-1] if self.status_logs else None

    @property
    def last_activity_at(self) -> datetime:
        log = self.last_log
        return log.waktu if log else self.tgl_pesan

    @property
    def is_stale(self) -> bool:
        return False  # dihitung oleh services.reports dengan konteks waktu


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), nullable=False, index=True)
    part_id: Mapped[int] = mapped_column(ForeignKey("parts.id"), nullable=False, index=True)
    qty: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    order: Mapped[Order] = relationship(back_populates="items")
    part: Mapped[Part] = relationship(back_populates="order_items")


class StatusLog(Base):
    __tablename__ = "status_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    catatan: Mapped[str | None] = mapped_column(String(300), nullable=True)
    waktu: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    order: Mapped[Order] = relationship(back_populates="status_logs")
    user: Mapped[User | None] = relationship(back_populates="status_logs")


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), nullable=False, index=True)
    pesan: Mapped[str] = mapped_column(Text, nullable=False)
    dibaca: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    waktu: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False, index=True)

    user: Mapped[User] = relationship(back_populates="notifications")
    order: Mapped[Order] = relationship(back_populates="notifications")

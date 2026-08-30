from __future__ import annotations

import argparse
from datetime import date

from sqlalchemy import select

from app.database import SessionLocal
from app.models import Account, Member, SystemRole
from app.security import hash_password


def create_admin(name: str, nickname: str, login_id: str, password: str) -> Member:
    with SessionLocal() as session:
        if session.scalar(select(Account).where(Account.login_id == login_id)) is not None:
            raise ValueError(f"이미 사용 중인 로그인 ID입니다: {login_id}")
        if session.scalar(select(Member).where(Member.nickname == nickname)) is not None:
            raise ValueError(f"이미 사용 중인 닉네임입니다: {nickname}")

        member = Member(
            name=name,
            nickname=nickname,
            joined_at=date.today(),
            system_role=SystemRole.ADMIN,
        )
        session.add(member)
        session.flush()
        session.add(
            Account(
                member_id=member.id,
                login_id=login_id,
                password_hash=hash_password(password),
                must_change_password=False,
            )
        )
        session.commit()
        session.refresh(member)
        return member


def main() -> None:
    parser = argparse.ArgumentParser(description="블라썸 최초 관리자 계정을 생성합니다.")
    parser.add_argument("--name", required=True)
    parser.add_argument("--nickname", required=True)
    parser.add_argument("--login-id", required=True)
    parser.add_argument("--password", required=True)
    args = parser.parse_args()
    if len(args.password) < 8:
        parser.error("비밀번호는 8자 이상이어야 합니다.")
    try:
        member = create_admin(args.name, args.nickname, args.login_id, args.password)
    except ValueError as error:
        parser.error(str(error))
    print(f"관리자 계정을 생성했습니다: {member.nickname} ({args.login_id})")


if __name__ == "__main__":
    main()

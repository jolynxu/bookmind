"""REST endpoints for highlights + notes on a book.

GET    /books/{id}/annotations              all of a book's annotations, in page order
POST   /books/{id}/annotations              create one (a highlight, optionally with a note)
PATCH  /books/{id}/annotations/{aid}        change its note and/or color
DELETE /books/{id}/annotations/{aid}        delete it
GET    /books/{id}/annotations/export       download them all: ?format=docx (Word) or ?format=pdf
"""
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Annotation, User
from app.routers.books import get_book_or_404
from app.schemas import AnnotationIn, AnnotationOut, AnnotationUpdate
from app.services.export import notes_docx, notes_pdf
from app.services.visitors import current_user

router = APIRouter(prefix="/books/{book_id}/annotations", tags=["annotations"])


def get_annotation_or_404(db: Session, book_id: int, annotation_id: int, user: User | None) -> Annotation:
    get_book_or_404(db, book_id, user)  # the book must be this user's
    # Filter by book too: /books/1/annotations/5 must not touch book 2's annotation 5.
    annotation = db.scalar(
        select(Annotation).where(Annotation.id == annotation_id, Annotation.book_id == book_id)
    )
    if annotation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Annotation not found")
    return annotation


def annotations_in_order(db: Session, book_id: int) -> list[Annotation]:
    """Reading order: by page, then oldest first."""
    stmt = (
        select(Annotation)
        .where(Annotation.book_id == book_id)
        .order_by(Annotation.page_number, Annotation.created_at, Annotation.id)
    )
    return list(db.scalars(stmt).all())


@router.get("", response_model=list[AnnotationOut])
def list_annotations(book_id: int, db: Session = Depends(get_db), user: User | None = Depends(current_user)):
    get_book_or_404(db, book_id, user)
    return annotations_in_order(db, book_id)


# format -> (make the file, its MIME type: tells the browser what kind of file it is)
EXPORTS = {
    "docx": (notes_docx, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "pdf": (notes_pdf, "application/pdf"),
}


@router.get("/export")
def export_annotations(
    book_id: int,
    # Literal: FastAPI itself answers 422 for any other value.
    format: Literal["docx", "pdf"] = Query(description="docx (Word) or pdf"),
    db: Session = Depends(get_db),
    user: User | None = Depends(current_user),
):
    book = get_book_or_404(db, book_id, user)
    make_file, media_type = EXPORTS[format]
    data = make_file(book, annotations_in_order(db, book_id))
    # "attachment" = download it (instead of showing it); the name is what it's
    # saved as. quote() keeps a title with any characters a valid header.
    filename = quote(f"{book.title} - notes.{format}")
    return Response(
        data,
        media_type=media_type,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )


@router.post("", response_model=AnnotationOut, status_code=status.HTTP_201_CREATED)
def create_annotation(
    book_id: int, body: AnnotationIn, db: Session = Depends(get_db), user: User | None = Depends(current_user)
):
    book = get_book_or_404(db, book_id, user)
    if body.page_number > book.page_count:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"This book has {book.page_count} pages")
    annotation = Annotation(book_id=book_id, **body.model_dump())
    db.add(annotation)
    db.commit()
    db.refresh(annotation)  # load created_at/updated_at, which the database filled in
    return annotation


@router.patch("/{annotation_id}", response_model=AnnotationOut)
def update_annotation(
    book_id: int,
    annotation_id: int,
    body: AnnotationUpdate,
    db: Session = Depends(get_db),
    user: User | None = Depends(current_user),
):
    annotation = get_annotation_or_404(db, book_id, annotation_id, user)
    # exclude_unset: only change the fields the client actually sent.
    for field, value in body.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(annotation, field, value)
    db.commit()
    db.refresh(annotation)
    return annotation


@router.delete("/{annotation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_annotation(
    book_id: int, annotation_id: int, db: Session = Depends(get_db), user: User | None = Depends(current_user)
):
    db.delete(get_annotation_or_404(db, book_id, annotation_id, user))
    db.commit()

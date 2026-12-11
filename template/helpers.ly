% ==============================================================================
% SCHEME HELPERS & DYNAMIC TITLE HANDLERS
% ==============================================================================

% Safe font generator for title (handles empty/missing 'title-font' gracefully)
#(define (title-font-override)
   (let ((tf (ly:parser-lookup 'title-font))
         (base `((font-size . 6) (font-series . bold))))
     (if (and (string? tf) (not (string=? tf "")))
         (cons (cons 'font-name tf) base)
         base)))

% Custom markup command to fetch title from either \header { title = ... } or #(define title ...)
#(define-markup-command (format-title layout props) ()
   (let* ((header-title (chain-assoc-get 'header:title props #f))
          (scheme-title (ly:parser-lookup 'title))
          (final-title (cond
                        ((string? header-title) header-title)
                        ((string? scheme-title) scheme-title)
                        (else "")))
          (font-list (title-font-override)))
     (interpret-markup layout props
       (markup #:override font-list final-title))))

% Evaluates total pages for use in the custom footer
#(define total-page-markup
   (markup (number->string (if (defined? 'total-page) total-page 1))))

% ==============================================================================
% SLUR HELPERS
% ==============================================================================

% When a slur breaks across a line, LilyPond computes each piece as an
% independent slur, so the pieces tilt apart at the break.  Instead, cut
% every piece from one virtual unbroken bezier, built from the first
% piece's natural start and the last piece's natural end: both sides of a
% break are then exact halves of one curve, so height, slope and bend all
% line up and the slur reads as if it never broke.  The middle of the
% virtual curve is lifted to the pieces' own curve heights near the break
% so melodies peaking there stay clear; slurs that change staves at a
% break keep LilyPond's defaults.
#(define (lerp p q t)
   (cons (+ (car p) (* t (- (car q) (car p))))
         (+ (cdr p) (* t (- (cdr q) (cdr p))))))

#(define (bezier-at pts t)
   (let* ((l0 (lerp (car pts) (cadr pts) t))
          (l1 (lerp (cadr pts) (caddr pts) t))
          (l2 (lerp (caddr pts) (cadddr pts) t)))
     (lerp (lerp l0 l1 t) (lerp l1 l2 t) t)))

% De Casteljau: left and right halves of the curve at parameter t
#(define (bezier-split pts t)
   (let* ((l0 (lerp (car pts) (cadr pts) t))
          (l1 (lerp (cadr pts) (caddr pts) t))
          (l2 (lerp (caddr pts) (cadddr pts) t))
          (m0 (lerp l0 l1 t))
          (m1 (lerp l1 l2 t))
          (c (lerp m0 m1 t)))
     (list (list (car pts) l0 m0 c)
           (list c m1 l2 (cadddr pts)))))

% parameter at which the bezier reaches the given x (x grows along it)
#(define (bezier-t-for-x pts target)
   (let loop ((lo 0.0) (hi 1.0))
     (if (< (- hi lo) 1e-6)
         (/ (+ lo hi) 2)
         (let ((mid (/ (+ lo hi) 2)))
           (if (< (car (bezier-at pts mid)) target) (loop mid hi) (loop lo mid))))))

% default control points of a broken piece, or #f on failure
#(define (neighbor-pts piece)
   (catch #t (lambda () (ly:slur::calc-control-points piece)) (lambda args #f)))

#(define (piece-pts-ok? pp)
   (and (list? pp) (= 4 (length pp))
        (let loop ((rest pp))
          (cond ((null? rest) #t)
                ((not (pair? (car rest))) #f)
                (else (loop (cdr rest)))))))

% index of this grob in the broken-pieces list, or #f
#(define (piece-position grob pieces)
   (let loop ((ps pieces) (i 0))
     (cond ((null? ps) #f)
           ((eq? (car ps) grob) i)
           (else (loop (cdr ps) (+ i 1))))))

% lift of the virtual curve's middle controls, so the seam rides at the
% height the pieces' own curves have near the break
#(define (seam-lift v all n seams dir)
   (let loop ((k 0) (d 0.0))
     (if (= k (- n 1))
         d
         (let* ((tk (list-ref seams k))
                (w (* 3.0 tk (- 1.0 tk)))
                (prev (list-ref all k))
                (next (list-ref all (+ k 1)))
                (est (/ (+ (+ (cdr (caddr prev)) (cdr (cadddr prev)))
                           (+ (cdr (car next)) (cdr (cadr next)))) 4))
                (vy (cdr (bezier-at v tk)))
                (excess (* dir (- est vy))))
           (loop (+ k 1)
                 (if (and (> w 0.1) (> excess 0.0))
                     (let ((dd (* dir (/ excess w))))
                       (if (> (abs dd) (abs d)) dd d))
                     d))))))

#(define (stitched-slur-points grob)
   (let ((pts (ly:slur::calc-control-points grob)))
     (catch #t
       (lambda ()
         (let* ((orig (ly:grob-original grob))
                (pieces (if (ly:grob? orig) (ly:spanner-broken-into orig) '()))
                (n (length pieces))
                (i (piece-position grob pieces))
                (all (map neighbor-pts pieces))
                (any-bad (let bad ((rest all))
                           (cond ((null? rest) #f)
                                 ((piece-pts-ok? (car rest)) (bad (cdr rest)))
                                 (else #t)))))
           (if (or (< n 2) (not i) any-bad)
               pts
               (virtual-slur-segment grob pts all n i))))
       (lambda args pts))))

% this piece's control points as a segment of the virtual unbroken curve
#(define (virtual-slur-segment grob pts all n i)
   (let* ((dir (let ((d (ly:grob-property grob 'direction))) (if (= d 0) 1 d)))
          (fst (car all))
          (lst (list-ref all (- n 1)))
          (offs (let loop ((acc (list 0.0)) (k 0))
                  (if (= k (- n 1))
                      (reverse acc)
                      (loop (cons (+ (car acc)
                                     (- (car (cadddr (list-ref all k)))
                                        (car (car (list-ref all (+ k 1))))))
                                  acc)
                              (+ k 1)))))
          (last-off (list-ref offs (- n 1)))
          (v (list (car fst) (cadr fst)
                   (cons (+ (car (caddr lst)) last-off) (cdr (caddr lst)))
                   (cons (+ (car (cadddr lst)) last-off) (cdr (cadddr lst))))))
     (if (not (and (< (car (car v)) (car (cadr v)))
                   (< (car (cadr v)) (car (caddr v)))
                   (< (car (caddr v)) (car (cadddr v)))))
         pts
         (let* ((seams (let loop ((k 0) (acc '()))
                         (if (= k (- n 1))
                             (reverse acc)
                             (let* ((prev (list-ref all k))
                                    (next (list-ref all (+ k 1))))
                               (if (> (abs (- (cdr (cadddr prev)) (cdr (car next)))) 4)
                                   (error "slur changes staves")
                                   (loop (+ k 1)
                                         (cons (bezier-t-for-x
                                                v
                                                (+ (list-ref offs k) (car (cadddr prev))))
                                               acc)))))))
                (ok? (let loop ((rest seams))
                       (cond ((null? rest) #t)
                             ((or (<= (car rest) 0.0) (>= (car rest) 1.0)) #f)
                             ((null? (cdr rest)) #t)
                             ((< (car rest) (cadr rest)) (loop (cdr rest)))
                             (else #f)))))
           (if (not ok?)
               pts
               (let* ((delta (seam-lift v all n seams dir))
                      (v2 (if (= delta 0.0)
                              v
                              (list (car v)
                                    (cons (car (cadr v)) (+ (cdr (cadr v)) delta))
                                    (cons (car (caddr v)) (+ (cdr (caddr v)) delta))
                                    (cadddr v))))
                      (segs (let loop ((cur v2) (lo 0.0) (k 0) (acc '()))
                              (if (= k (- n 1))
                                  (reverse (cons cur acc))
                                  (let ((halves (bezier-split
                                                 cur
                                                 (/ (- (list-ref seams k) lo) (- 1.0 lo)))))
                                    (loop (cadr halves) (list-ref seams k) (+ k 1)
                                          (cons (car halves) acc))))))
                      (off-i (list-ref offs i)))
                 (map (lambda (p) (cons (- (car p) off-i) (cdr p)))
                      (list-ref segs i))))))))

\version "2.24.3"

#(define title      "空から降ってきた少女")
#(define title-font "Zen Antique")
#(define source     "钢琴故事 - 久石让经典钢琴作品全集")
#(define total-page 3)

\include "../../template/base.ly"

\score {
  \new PianoStaff <<
    \chords {
      % Rubato — mm. 1–8
      s1 | s1 | s1 | s1 |
      s1 | s1 | s1 | s1 |

      % Andantino — mm. 9–24
      s1 | s1 | s1 | s1 |
      s1 | s1 | s1 | s1 |
      s1 | s1 | s1 | s1 |
      s1 | s1 | s1 | s1 |

      % Middle section — mm. 25–40
      s1 | s1 | s1 | s1 |
      s1 | s1 | s1 | s1 |
      s1 | s1 | s1 | s1 |
      s1 | s1 | s1 | s1 |

      % Return — mm. 41–56
      s1 | s1 | s1 | s1 |
      s1 | s1 | s1 | s1 |
      s1 | s1 | s1 | s1 |
      s1 | s1 | s1 | s1 |

      % Ending — mm. 57–62
      s1 | s1 | s2 | s1 |
      s1 | s1 |
    }
    \new Staff {
      \clef treble
      \key f \major
      \numericTimeSignature
      \time 4/4
      \set PianoStaff.connectArpeggios = ##t

      % Rubato — mm. 1–8
      \tempo "Rubato" <c''' d''' g'''>4.\arpeggio d'''8 d'''2~ | d'''1 | <bf'' c''' f'''>4.\arpeggio c'''8 c'''2~ | c'''1 | \break
      <f'' bf'' ef'''>1\arpeggio | f'''1 | <g'' a'' d'''>2\arpeggio\fermata r4 d''8[ e''8] \bar "||" | \tempo "Andantino" \time 4/4 f''4. e''8 f''4 a''4 | \break

      % Andantino — mm. 9–24
      e''2. a'4 | d''4. c''8 d''4 f''4 | c''2. a'4 | bf'4. a'8 bf'4 f''4 | \break
      a'2. f''4 | <gs' e''>4. b'!8 b'4 e''4 | e''2. d''8[ e''8] | f''4. e''8 f''4 a''4 | \break
      e''2. a'4 | d''4. c''8 d''4 f''4 | c''2. a'4 | bf'4 f''8 e''4. f''4 | \break
      g''4 a''8[ f''8~] f''2 | <bf' f''>8[ e''8] d''4 <g' e''>4 cs''4 | <f' a' d''>2.\arpeggio f''8[ g''8] \bar "||" | a''4. g''8 a''4 c'''4 | \break

      % Middle section — mm. 25–40
      g''2.~ g''8[ c''8] | f''4. e''8 f''4 a''4 | a''1 | d''8[ e''8] f''4 e''8[ f''8] g''4 | \break
      f''4. c''8 c''2 | <d'' f'' bf''>4\arpeggio a''4 g''4 f''4 | a''1 | cs'2. a''4 | \break
      d'''2 c'''2 | a''4 g''8[ f''8~] f''2 | g''4 f''8[ g''8~] g''4 c'''4 | a''2. a''4 | \break
      d'''2 c'''2 | <a' d'' a''>4\arpeggio g''8[ f''8~] f''2 | g''4 f''8[ g''8~] g''4 e''4 | d''2. d''8[ e''8] \bar "||" | \break

      % Return — mm. 41–56
      f''4. e''8 f''4 a''4 | e''2.~ e''8[ a'8] | d''4. c''8 d''4 f''4 | c''2. r8 a'8 | \break
      bf'4. a'8 bf'4 f''4 | a'2. f''4 | e''4. b'!8 b'4 e''4 | e''2. d''8[ e''8] | \break
      f''4. e''8 f''4 a''4 | e''2.~ e''8[ a'8] | d''4. c''8 d''4 f''4 | c''2. a'4 | \break
      bf'4 f''8 e''4. f''4 | g''4 a''8[ f''8~] f''2 | f''8[ e''8] d''4 e''4 cs''4 | d''2._\markup { \italic "rit." } d'8[ e'8] | \break

      % Ending — mm. 57–62
      f'4. e'8 f'4 a'4 | e'2 r8 a8[ bf8 c'8] | \time 2/4 d'2 | \time 4/4 d''8[ a''8 g''8 a''8] d'''8[ a''8 g''8 a''8] | \break
      d''8[ a''8 g''8 a''8] d'''8[ a''8 g''8 a''8] | d''1 \bar "|."
    }
    \new Dynamics {
      % Rubato — mm. 1–8
      s1\mp | s1 | s1 | s1 |
      s1    | s1 | s1 | s1\mf |

      % Andantino — mm. 9–24
      s1 | s1 | s1 | s1 |
      s1 | s1 | s1 | s1 |
      s1 | s1 | s1 | s1 |
      s1 | s1 | s1 | s1\mf |

      % Middle section — mm. 25–40
      s1    | s1 | s1    | s1\< |
      s1\!  | s1 | s1\<  | s1\!\f |
      s1    | s1 | s1    | s1 |
      s1    | s1 | s1    | s2.\> s4\! |

      % Return — mm. 41–56
      s1\mf | s1 | s1    | s1 |
      s1    | s1 | s1\<  | s1\! |
      s1\f  | s1 | s1    | s1 |
      s1    | s1 | s1    | s1 |

      % Ending — mm. 57–62
      s1\mp | s1 | s2 | s1\p |
      s1    | s1 |
    }
    \new Staff {
      \clef treble
      \key f \major
      \numericTimeSignature
      \time 4/4

      % Rubato — mm. 1–8
      <ef' bf' d''>4.\arpeggio s8 s2 | R1 | <d' a' c''>4.\arpeggio s8 s2 | R1 |
      <d' g' c''>1\arpeggio | R1 | <a e' a'>2\arpeggio \clef bass s2 | \time 4/4 <d' e' f'>1 |

      % Andantino — mm. 9–24
      <c' e' f'>1 | <bf d' f'>1 | <a f' g'>1 | <g bf d'>1 |
      <f a d'>1   | <e d'>1     | a1         | <d' e' f'>1 |
      <c' e' f'>1 | <bf d' f'>1 | <a f' g'>1 | <g bf d'>1 |
      d4 a4 d'2   | g2 a2       | d4 a4 d'2\fermata | f4 c'4 a'4 c'4 |

      % Middle section — mm. 25–40
      e4 c'4 g'4 c'4 | d4 a4 f'4 a4 | c4 a4 e'4 a4 | bf,4 f4 bf,4 g4 |
      a,4 f4 c'4 f4 | g,4 d4 bf4 d4 | a,4 e8[ a8] d'8[ e'8 a'8 e'8] | a,4 e4 a4 a,4 |
      d8[ a8 f'8 a8] e'8[ a8 d'8 a8] | bf,4 f8[ d'8~] d'8[ f8 d'8 f8] | c8[ g8 c'8 e'8~] e'8[ c'8] g4 | f,8[ c8 a8 c8~] c8[ a8] <e, e>4 |
      d,8[ a,8 d8 f8] a8[ f8 d'8 f8] | bf,4 f8[ d'8~] d'8[ f8 d'8 f8] | c8[ g8 c'8 e'8~] e'8[ c'8] g4 | d4 a4 d'2 |

      % Return — mm. 41–56
      d4 a4 f'4 a4 | c4 a4 e'4 a4 | bf,4 f4 d'4 f4 | a,4 f4 c'4 f4 |
      g,4 d4 bf4 d4 | f,4 f4 a4 d'4 | e,8[ b,!8 e8 gs8] b!8[ gs8 e'8 b8] | a,8[ e8 a8 cs'8] e'2 |
      d8[ a8 f'8 a8] e'8[ a8 d'8 a8] | c8[ a8 e'8 a8] d'8[ a8 c'8 a8] | bf,8[ f8 d'8 f8] c'8[ f8 bf8 f8] | a,8[ f8 c'8 f8] a8[ f8 c'8 f8] |
      g,8[ d8 bf8 d8] a8[ d8 g8 d8] | d,8[ a,8 e8 f8] c'2 | <g d'>2 a2 | d4 a4 d'2 |

      % Ending — mm. 57–62
      <d a>2 s2 | <c a>1 | \time 2/4 <bf, f a>2~ | \time 4/4 <bf, f a>1~ |
      <bf, f a>1~ | <bf, f a>1 \bar "|."
    }
  >>
  \layout {}
  \midi {}
}

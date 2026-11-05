import { useEffect, useMemo, useRef, useState } from 'react'
import { Brand, BotAvatar } from './Brand'
import { Icon } from './Icon'
import { Modal } from './Modal'
import { ProductCard } from './ProductCard'
import { categories, formatPrice, products } from '../data/products'
import type { Category, Product } from '../data/products'

export function Storefront({ onOpenChat }: { onOpenChat: () => void }) {
  const [category, setCategory] = useState<Category>('All objects')
  const [search, setSearch] = useState('')
  const [searchOpen, setSearchOpen] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)
  const [selected, setSelected] = useState<Product | null>(null)
  const [bagOpen, setBagOpen] = useState(false)
  const [bag, setBag] = useState<Record<string, number>>({})
  const [toast, setToast] = useState('')
  const toastTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  useEffect(
    () => () => {
      if (toastTimer.current) clearTimeout(toastTimer.current)
    },
    [],
  )
  const filtered = useMemo(
    () =>
      products.filter(
        (product) =>
          (category === 'All objects' || product.category === category) &&
          `${product.name} ${product.material} ${product.category}`
            .toLowerCase()
            .includes(search.toLowerCase().trim()),
      ),
    [category, search],
  )
  const bagCount = Object.values(bag).reduce((sum, count) => sum + count, 0)
  const bagProducts = products.filter((product) => bag[product.id] > 0)
  const subtotal = bagProducts.reduce((sum, product) => sum + product.price * bag[product.id], 0)

  function addToBag(product: Product) {
    setBag((current) => ({ ...current, [product.id]: (current[product.id] ?? 0) + 1 }))
    setToast(`${product.name} added to your bag`)
    if (toastTimer.current) clearTimeout(toastTimer.current)
    toastTimer.current = setTimeout(() => setToast(''), 3500)
  }

  function changeQuantity(id: string, amount: number) {
    setBag((current) => ({ ...current, [id]: Math.max(0, current[id] + amount) }))
  }

  return (
    <>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <div className="announcement">
        <span>Good things, delivered.</span> Free shipping on orders $100+{' '}
        <Icon name="arrow" size={14} />
        <span className="announcement-demo">A FICTIONAL STORE. A REAL LITTLE DEMO.</span>
      </div>
      <header className="site-header">
        <a className="brand-link" href="#" aria-label="Forma home">
          <Brand />
        </a>
        <nav className="desktop-nav" aria-label="Main navigation">
          <a className="nav-active" href="#collection">
            Shop all <Icon name="chevronDown" size={13} />
          </a>
          <a
            href="#collection"
            onClick={() => {
              setCategory('All objects')
              setSearch('')
            }}
          >
            New arrivals
            <span className="nav-new-dot" />
          </a>
          <a href="#our-story">Our story</a>
          <a href="#a-little-help">A little help</a>
        </nav>
        <div className="header-actions">
          <button
            className={`icon-button ${searchOpen ? 'is-active' : ''}`}
            onClick={() => setSearchOpen((current) => !current)}
            aria-label={searchOpen ? 'Close product search' : 'Search products'}
            aria-expanded={searchOpen}
            aria-controls="product-search"
          >
            <Icon name={searchOpen ? 'close' : 'search'} size={21} />
          </button>
          <span className="header-action-divider" />
          <button
            className="bag-button"
            onClick={() => setBagOpen(true)}
            aria-label={`Open shopping bag, ${bagCount} ${bagCount === 1 ? 'item' : 'items'}`}
          >
            <Icon name="bag" size={21} />
            <span className="bag-text">Bag</span>
            <span className="bag-count">{bagCount}</span>
          </button>
          <button
            className="mobile-menu-button icon-button"
            aria-label={menuOpen ? 'Close navigation' : 'Open navigation'}
            onClick={() => setMenuOpen((current) => !current)}
            aria-expanded={menuOpen}
            aria-controls="mobile-navigation"
          >
            <Icon name={menuOpen ? 'close' : 'menu'} />
          </button>
        </div>
      </header>
      {searchOpen && (
        <form
          id="product-search"
          className="search-bar"
          onSubmit={(event) => {
            event.preventDefault()
            document.getElementById('collection')?.scrollIntoView({ behavior: 'smooth' })
          }}
        >
          <Icon name="search" />
          <label htmlFor="search-input" className="sr-only">
            Search the collection
          </label>
          <input
            autoFocus
            id="search-input"
            value={search}
            onChange={(event) => {
              setSearch(event.target.value)
              setCategory('All objects')
            }}
            placeholder="Find your next favorite thing…"
            type="search"
          />
          <button type="submit">
            Search <Icon name="arrow" size={16} />
          </button>
        </form>
      )}
      {menuOpen && (
        <nav id="mobile-navigation" className="mobile-nav" aria-label="Mobile navigation">
          {[
            { label: 'Shop the collection', href: '#collection' },
            { label: 'Our story', href: '#our-story' },
            { label: 'A little help', href: '#a-little-help' },
          ].map((link) => (
            <a key={link.href} href={link.href} onClick={() => setMenuOpen(false)}>
              {link.label}
              <Icon name="arrow" size={17} />
            </a>
          ))}
        </nav>
      )}
      <main id="main">
        <section className="hero" aria-labelledby="hero-heading">
          <div className="hero-copy">
            <p className="eyebrow">
              <span />
              OBJECTS FOR THE EVERYDAY
            </p>
            <h1 id="hero-heading">
              A little more
              <br />
              at <em>home.</em>
            </h1>
            <p className="hero-description">
              Thoughtful pieces. Natural textures.
              <br />
              Good things that make a space yours.
            </p>
            <a href="#collection" className="button-primary">
              Find your everyday favorites <Icon name="arrow" size={18} />
            </a>
            <div className="hero-footnote">
              <span className="little-star">✳</span>
              <span>Made to be loved. And lived with.</span>
            </div>
          </div>
          <div className="hero-image">
            <img
              src="/images/hero.jpg"
              alt="A sunlit living room with natural wood, soft neutral furniture, and thoughtfully arranged objects"
              width="1800"
              height="1200"
              fetchPriority="high"
            />
            <span className="hero-image-shade" />
            <div className="hero-image-caption">
              <span>THE ART OF FEELING AT HOME</span>
              <span>Vol. 01 — Everyday living</span>
            </div>
            <div className="image-sticker">
              <span>Less, but</span>
              <strong>lovelier.</strong>
              <svg viewBox="0 0 70 25" aria-hidden="true">
                <path
                  d="M5 14 Q32 4 65 10 M55 3l10 7-9 8"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.5"
                />
              </svg>
            </div>
          </div>
        </section>
        <section className="values-strip" aria-label="Our store promises">
          <div>
            <Icon name="leaf" size={20} />
            <span>Thoughtfully made</span>
          </div>
          <span className="values-dot">·</span>
          <div>
            <Icon name="truck" size={21} />
            <span>Free shipping over $100</span>
          </div>
          <span className="values-dot">·</span>
          <div>
            <Icon name="return" size={19} />
            <span>30-day happy returns</span>
          </div>
          <span className="values-dot">·</span>
          <div>
            <Icon name="chat" size={19} />
            <span>A little help, always here</span>
          </div>
        </section>
        <section
          className="collection section-container"
          id="collection"
          aria-labelledby="collection-heading"
        >
          <div className="collection-heading">
            <div>
              <p className="eyebrow">THE EVERYDAY EDIT</p>
              <h2 id="collection-heading">
                Small things. <em>Lovely impact.</em>
              </h2>
            </div>
            <a
              href="#collection"
              className="text-link"
              onClick={() => {
                setCategory('All objects')
                setSearch('')
              }}
            >
              Explore the collection <Icon name="arrowUpRight" size={17} />
            </a>
          </div>
          <div className="collection-tools">
            <div className="category-filters" aria-label="Filter products by category">
              {categories.map((item) => (
                <button
                  key={item}
                  className={item === category ? 'category-active' : ''}
                  aria-pressed={item === category}
                  onClick={() => setCategory(item)}
                >
                  {item}
                </button>
              ))}
            </div>
            <span className="product-count" role="status">
              {filtered.length} considered {filtered.length === 1 ? 'object' : 'objects'}
            </span>
          </div>
          <div className="product-grid">
            {filtered.map((product) => (
              <ProductCard
                key={product.id}
                product={product}
                onSelect={setSelected}
                onAdd={addToBag}
              />
            ))}
          </div>
          {filtered.length === 0 && (
            <div className="empty-products">
              <Icon name="search" size={28} />
              <h3>No little treasures here just yet.</h3>
              <p>Try another search, or explore the whole collection.</p>
              <button
                className="text-link"
                onClick={() => {
                  setSearch('')
                  setCategory('All objects')
                }}
              >
                Show all objects <Icon name="arrow" size={16} />
              </button>
            </div>
          )}
        </section>
        <section id="a-little-help" className="support-banner section-container">
          <div className="support-banner-content">
            <div className="support-avatar-wrap">
              <BotAvatar />
              <span className="support-sparkle">✦</span>
            </div>
            <div>
              <p className="eyebrow">A LITTLE HELP GOES A LONG WAY</p>
              <h2>
                Good questions. <em>Thoughtful answers.</em>
              </h2>
              <p>Meet Milo, your always-here shopping sidekick. Go on, say hello.</p>
            </div>
          </div>
          <button className="button-secondary" onClick={onOpenChat}>
            Let’s chat <Icon name="chat" size={18} />
          </button>
          <span className="banner-doodle" aria-hidden="true">
            hello!
          </span>
        </section>
        <section id="our-story" className="story-section section-container">
          <span className="story-symbol" aria-hidden="true">
            ✳
          </span>
          <p className="eyebrow">A NOTE FROM FORMA</p>
          <h2>
            For the spaces we make.
            <br />
            And the lives we live in them.
          </h2>
          <p>
            We believe the best things in a home are the ones that feel like you. A soft place to
            land. A favorite morning mug. Beautiful, useful objects with a little soul.
          </p>
          <span className="story-signature">Make yourself at home.</span>
        </section>
      </main>
      <footer className="site-footer">
        <a href="#" aria-label="Forma home">
          <Brand small />
        </a>
        <p>A fictional storefront, built to bring better conversations to life.</p>
        <span>© {new Date().getFullYear()} Forma · Frontend demo · Prices in AUD</span>
      </footer>
      <div className={`store-toast ${toast ? 'store-toast-visible' : ''}`} role="status">
        {toast && (
          <>
            <span className="toast-check">
              <Icon name="check" size={15} />
            </span>
            <span>{toast}</span>
            <button
              onClick={() => {
                setToast('')
                setBagOpen(true)
              }}
            >
              View bag <Icon name="arrow" size={14} />
            </button>
          </>
        )}
      </div>
      {selected && (
        <Modal title={selected.name} onClose={() => setSelected(null)}>
          <div className="product-detail">
            <img src={selected.image} alt={selected.imageAlt} width="700" height="800" />
            <div>
              <p className="eyebrow">{selected.category}</p>
              <h3>{selected.name}</h3>
              <p className="detail-price">
                {formatPrice(selected.price)} <small>AUD</small>
              </p>
              <p>{selected.description}</p>
              <p className="product-material">{selected.material}</p>
              <button className="button-primary" onClick={() => addToBag(selected)}>
                Add to bag <Icon name="plus" size={18} />
              </button>
              <p className="demo-disclaimer">Illustrative product. Shopping bag is for demo use.</p>
            </div>
          </div>
        </Modal>
      )}
      {bagOpen && (
        <Modal title="Your little collection" onClose={() => setBagOpen(false)} drawer>
          {bagCount === 0 ? (
            <div className="empty-bag">
              <Icon name="bag" size={38} />
              <h3>Room for something lovely.</h3>
              <p>Your bag is empty. Let’s find a new favorite.</p>
              <button
                className="button-primary"
                onClick={() => {
                  setBagOpen(false)
                  document.getElementById('collection')?.scrollIntoView({ behavior: 'smooth' })
                }}
              >
                Explore the collection <Icon name="arrow" size={17} />
              </button>
            </div>
          ) : (
            <>
              <p className="bag-note">
                <Icon name="truck" size={17} />
                {subtotal >= 100
                  ? 'Your little collection qualifies for free shipping.'
                  : `${formatPrice(100 - subtotal)} away from free shipping.`}
              </p>
              <div className="bag-items">
                {bagProducts.map((product) => (
                  <div className="bag-item" key={product.id}>
                    <img src={product.image} alt={product.imageAlt} width="90" height="105" />
                    <div className="bag-item-info">
                      <h3>{product.name}</h3>
                      <p>{formatPrice(product.price)}</p>
                      <div className="quantity-control">
                        <button
                          onClick={() => changeQuantity(product.id, -1)}
                          aria-label={`Remove one ${product.name}`}
                        >
                          <Icon name="minus" size={14} />
                        </button>
                        <span aria-label={`Quantity ${bag[product.id]}`}>{bag[product.id]}</span>
                        <button
                          onClick={() => changeQuantity(product.id, 1)}
                          aria-label={`Add one ${product.name}`}
                        >
                          <Icon name="plus" size={14} />
                        </button>
                      </div>
                    </div>
                    <strong>{formatPrice(product.price * bag[product.id])}</strong>
                  </div>
                ))}
              </div>
              <div className="bag-subtotal">
                <span>Subtotal</span>
                <strong>
                  {formatPrice(subtotal)} <small>AUD</small>
                </strong>
              </div>
              <div className="checkout-demo">
                <Icon name="sparkle" size={18} />
                <div>
                  <strong>A little preview, for now.</strong>
                  <p>This is a fictional store. Checkout and payments are not enabled.</p>
                </div>
              </div>
              <button
                className="button-secondary w-full justify-center"
                onClick={() => setBagOpen(false)}
              >
                Keep exploring <Icon name="arrow" size={17} />
              </button>
            </>
          )}
        </Modal>
      )}
    </>
  )
}

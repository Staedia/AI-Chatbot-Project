import { Icon } from './Icon'
import { formatPrice } from '../data/products'
import type { Product } from '../data/products'

export function ProductCard({
  product,
  onSelect,
  onAdd,
}: {
  product: Product
  onSelect: (product: Product) => void
  onAdd: (product: Product) => void
}) {
  return (
    <article className="product-card">
      <div className={`product-image-wrap product-image-${product.id}`}>
        <button
          className="product-image-button"
          onClick={() => onSelect(product)}
          aria-label={`View ${product.name}`}
        >
          <img src={product.image} alt={product.imageAlt} width="700" height="800" loading="lazy" />
        </button>
        {product.label && <span className="product-badge">{product.label}</span>}
        <button
          className="product-add"
          onClick={() => onAdd(product)}
          aria-label={`Add ${product.name} to bag`}
          title="Add to bag"
        >
          <Icon name="plus" size={20} />
        </button>
      </div>
      <div className="product-info">
        <button onClick={() => onSelect(product)}>{product.name}</button>
        <span>{formatPrice(product.price)}</span>
      </div>
      <p className="product-material">{product.material}</p>
      <div className="product-swatches" aria-label={`Available in ${product.colors.length} colors`}>
        {product.colors.map((color) => (
          <span key={color} style={{ background: color }} />
        ))}
      </div>
    </article>
  )
}
